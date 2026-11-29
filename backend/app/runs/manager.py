"""Create, execute, cancel and inspect runs."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import structlog
from pydantic import ValidationError
from sqlalchemy import select, update

from app.core.events import EventType
from app.core.ids import new_id
from app.core.runs import RunCreate, RunInfo, RunKind, RunKindInfo, RunStatus
from app.runs.event_bus import EventBus
from app.storage.db import Database
from app.storage.models import Run
from app.storage.types import utcnow

log = structlog.get_logger(__name__)


class RunNotFoundError(KeyError):
    def __init__(self, run_id: str) -> None:
        super().__init__(run_id)
        self.run_id = run_id

    def __str__(self) -> str:
        return f"Run '{self.run_id}' not found"


class RunKindNotAvailableError(ValueError):
    pass


class RunContext:
    """What a run handler uses to report progress. Every helper publishes one event."""

    def __init__(self, run_id: str, kind: RunKind, params: dict[str, Any], bus: EventBus) -> None:
        self.run_id = run_id
        self.kind = kind
        self.params = params
        self._bus = bus

    async def emit(
        self, type_: EventType, stage: str | None = None, data: dict[str, Any] | None = None
    ) -> None:
        await self._bus.publish(self.run_id, type_, stage, data)

    async def stage_started(self, stage: str, data: dict[str, Any] | None = None) -> None:
        await self.emit(EventType.STAGE_STARTED, stage, data)

    async def progress(
        self, stage: str, current: int, total: int, message: str | None = None
    ) -> None:
        await self.emit(
            EventType.STAGE_PROGRESS,
            stage,
            {"current": current, "total": total, "message": message},
        )

    async def artifact(self, stage: str, data: dict[str, Any]) -> None:
        await self.emit(EventType.STAGE_ARTIFACT, stage, data)

    async def metric(self, stage: str, name: str, value: float, unit: str | None = None) -> None:
        await self.emit(EventType.STAGE_METRIC, stage, {"name": name, "value": value, "unit": unit})

    async def stage_completed(self, stage: str, data: dict[str, Any] | None = None) -> None:
        await self.emit(EventType.STAGE_COMPLETED, stage, data)

    async def token(self, stage: str, text: str) -> None:
        await self.emit(EventType.LLM_TOKEN, stage, {"text": text})

    async def log(self, message: str, level: str = "info", stage: str | None = None) -> None:
        await self.emit(EventType.LOG, stage, {"level": level, "message": message})


RunHandler = Callable[[RunContext], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class HandlerSpec:
    handler: RunHandler
    description: str
    phase: int
    validate: Callable[[dict[str, Any]], dict[str, Any]] | None = None


# What each run kind will do and in which roadmap phase it arrives (shown in the UI).
PLANNED_KINDS: dict[RunKind, tuple[str, int]] = {
    RunKind.DEMO: ("Simulated pipeline run for testing live streaming", 0),
    RunKind.INGEST: ("Parse, chunk, embed and index a document", 1),
    RunKind.QUERY: ("Answer a question through a pipeline recipe", 1),
    RunKind.PARSE: ("Run one parser and its transforms, and measure the result", 2),
    RunKind.CHUNK: ("Chunk a parsed document, apply enrichers, and diagnose the chunks", 3),
    RunKind.EMBED: ("Embed chunks with one model", 4),
    RunKind.INDEX: ("Build a vector or sparse index", 4),
    RunKind.EVAL: ("Score a recipe against a golden question set", 9),
    RunKind.EXPERIMENT: ("Compare many recipes on a golden set", 9),
}


def _run_info(row: Run) -> RunInfo:
    return RunInfo.model_validate(row)


class RunManager:
    def __init__(
        self,
        db: Database,
        bus: EventBus,
        handlers: dict[RunKind, HandlerSpec],
        *,
        max_concurrent: int = 4,
    ) -> None:
        self.db = db
        self.bus = bus
        self.handlers = handlers
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def kinds(self) -> list[RunKindInfo]:
        return [
            RunKindInfo(kind=kind, available=kind in self.handlers, description=desc, phase=phase)
            for kind, (desc, phase) in PLANNED_KINDS.items()
        ]

    async def create(self, request: RunCreate) -> RunInfo:
        spec = self.handlers.get(request.kind)
        if spec is None:
            phase = PLANNED_KINDS.get(request.kind, ("", 0))[1]
            raise RunKindNotAvailableError(
                f"Run kind '{request.kind.value}' arrives in Phase {phase} of the roadmap"
            )
        params = spec.validate(request.params) if spec.validate else request.params
        row = Run(
            id=new_id("run"),
            kind=request.kind.value,
            status=RunStatus.QUEUED.value,
            params=params,
            workspace_id=request.workspace_id,
            created_at=utcnow(),
        )
        async with self.db.session() as session:
            session.add(row)
            await session.commit()
        self.bus.open(row.id)
        task = asyncio.create_task(self._execute(row.id, request.kind, params, spec), name=row.id)
        self._tasks[row.id] = task
        task.add_done_callback(self._forget_task)
        return _run_info(row)

    def _forget_task(self, task: asyncio.Task[None]) -> None:
        self._tasks.pop(task.get_name(), None)

    async def _set(self, run_id: str, **values: Any) -> None:
        async with self.db.session() as session:
            await session.execute(update(Run).where(Run.id == run_id).values(**values))
            await session.commit()

    async def _execute(
        self, run_id: str, kind: RunKind, params: dict[str, Any], spec: HandlerSpec
    ) -> None:
        try:
            async with self._semaphore:
                await self._set(run_id, status=RunStatus.RUNNING.value, started_at=utcnow())
                await self.bus.publish(run_id, EventType.RUN_STARTED, data={"kind": kind.value})
                context = RunContext(run_id, kind, params, self.bus)
                try:
                    result = await spec.handler(context)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    log.exception("run.failed", run_id=run_id, kind=kind.value)
                    message = str(exc) or type(exc).__name__
                    await self._set(
                        run_id, status=RunStatus.FAILED.value, error=message, finished_at=utcnow()
                    )
                    await self.bus.publish(
                        run_id,
                        EventType.RUN_FAILED,
                        data={"error": message, "error_type": type(exc).__name__},
                    )
                    return
                await self._set(
                    run_id, status=RunStatus.COMPLETED.value, result=result, finished_at=utcnow()
                )
                await self.bus.publish(run_id, EventType.RUN_COMPLETED, data={"result": result})
        except asyncio.CancelledError:
            await asyncio.shield(self._mark_cancelled(run_id))
            raise

    async def _mark_cancelled(self, run_id: str) -> None:
        await self._set(run_id, status=RunStatus.CANCELLED.value, finished_at=utcnow())
        with contextlib.suppress(RuntimeError):  # already finished
            await self.bus.publish(run_id, EventType.RUN_CANCELLED, data={})

    async def cancel(self, run_id: str) -> bool:
        await self.get(run_id)  # raises RunNotFoundError
        task = self._tasks.get(run_id)
        if task is None or task.done():
            return False
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return True

    async def get(self, run_id: str) -> RunInfo:
        async with self.db.session() as session:
            row = await session.get(Run, run_id)
            if row is None:
                raise RunNotFoundError(run_id)
            return _run_info(row)

    async def list(self, limit: int = 50) -> list[RunInfo]:
        async with self.db.session() as session:
            rows = await session.scalars(select(Run).order_by(Run.created_at.desc()).limit(limit))
            return [_run_info(row) for row in rows]

    async def mark_interrupted(self) -> int:
        """Runs left queued/running by a previous process can never finish: mark them failed."""
        async with self.db.session() as session:
            result = await session.execute(
                update(Run)
                .where(Run.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]))
                .values(
                    status=RunStatus.FAILED.value,
                    error="Interrupted by a server restart",
                    finished_at=utcnow(),
                )
            )
            await session.commit()
            return int(getattr(result, "rowcount", 0) or 0)

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def validation_errors(exc: ValidationError) -> list[dict[str, Any]]:
    return [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg", ""), "type": err.get("type", "")}
        for err in exc.errors()
    ]
