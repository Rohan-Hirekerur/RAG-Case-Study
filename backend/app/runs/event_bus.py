"""Fan-out of run events to live subscribers, with persistence and replay.

Every event gets the next ``seq`` for its run. Active runs keep their events in memory, so a
subscriber that connects late (or reconnects with ``Last-Event-ID``) first receives everything it
missed, then live events. Events are written to SQLite in small batches; once a run is finished
and evicted from memory, subscribers replay it from the database.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import OrderedDict
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select

from app.core.events import TERMINAL_EVENT_TYPES, EventType, RunEvent
from app.storage.db import Database
from app.storage.models import RunEventRow

log = structlog.get_logger(__name__)


class _Channel:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.events: list[RunEvent] = []
        self.closed = False
        self.condition = asyncio.Condition()


class EventBus:
    def __init__(
        self, db: Database, *, flush_interval: float = 0.25, retain_finished: int = 32
    ) -> None:
        self.db = db
        self.flush_interval = flush_interval
        self.retain_finished = retain_finished
        self._channels: dict[str, _Channel] = {}
        self._finished: OrderedDict[str, None] = OrderedDict()
        self._pending: list[RunEvent] = []
        self._flush_lock = asyncio.Lock()
        self._writer: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._writer is None:
            self._writer = asyncio.create_task(self._writer_loop(), name="event-bus-writer")

    async def stop(self) -> None:
        if self._writer is not None:
            self._writer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._writer
            self._writer = None
        await self.flush()

    def open(self, run_id: str) -> None:
        self._channels.setdefault(run_id, _Channel(run_id))

    async def publish(
        self,
        run_id: str,
        type_: EventType,
        stage: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> RunEvent:
        channel = self._channels.get(run_id)
        if channel is None:
            channel = self._channels[run_id] = _Channel(run_id)
        if channel.closed:
            raise RuntimeError(f"Run {run_id} has already finished")
        event = RunEvent(
            run_id=run_id,
            seq=len(channel.events) + 1,
            ts=datetime.now(UTC),
            type=type_,
            stage=stage,
            data=data or {},
        )
        async with channel.condition:
            channel.events.append(event)
            if type_ in TERMINAL_EVENT_TYPES:
                channel.closed = True
            channel.condition.notify_all()
        self._pending.append(event)
        if channel.closed:
            await self.flush()
            self._retire(run_id)
        return event

    def _retire(self, run_id: str) -> None:
        """Keep the most recent finished runs in memory for fast replay; evict older ones."""
        self._finished[run_id] = None
        self._finished.move_to_end(run_id)
        while len(self._finished) > self.retain_finished:
            old_id, _ = self._finished.popitem(last=False)
            self._channels.pop(old_id, None)

    async def flush(self) -> None:
        async with self._flush_lock:
            if not self._pending:
                return
            batch, self._pending = self._pending, []
            async with self.db.session() as session:
                session.add_all(
                    RunEventRow(
                        run_id=e.run_id,
                        seq=e.seq,
                        ts=e.ts,
                        type=e.type.value,
                        stage=e.stage,
                        data=e.data,
                    )
                    for e in batch
                )
                await session.commit()

    async def _writer_loop(self) -> None:
        while True:
            await asyncio.sleep(self.flush_interval)
            try:
                await self.flush()
            except (
                Exception
            ):  # keep the writer alive; the next flush retries nothing lost in memory
                log.exception("event_bus.flush_failed")

    async def _load(self, run_id: str, after_seq: int) -> list[RunEvent]:
        async with self.db.session() as session:
            rows = await session.scalars(
                select(RunEventRow)
                .where(RunEventRow.run_id == run_id, RunEventRow.seq > after_seq)
                .order_by(RunEventRow.seq)
            )
            return [
                RunEvent(
                    run_id=row.run_id,
                    seq=row.seq,
                    ts=row.ts,
                    type=EventType(row.type),
                    stage=row.stage,
                    data=row.data,
                )
                for row in rows
            ]

    async def subscribe(self, run_id: str, after_seq: int = 0) -> AsyncIterator[RunEvent]:
        """Yield events with ``seq > after_seq``; finishes after the run's terminal event."""
        channel = self._channels.get(run_id)
        if channel is None:
            for event in await self._load(run_id, after_seq):
                yield event
            return
        index = max(0, min(after_seq, len(channel.events)))
        while True:
            async with channel.condition:
                while index >= len(channel.events) and not channel.closed:
                    await channel.condition.wait()
                fresh = channel.events[index:]
                index = len(channel.events)
                closed = channel.closed
            for event in fresh:
                yield event
            if closed and index >= len(channel.events):
                return
