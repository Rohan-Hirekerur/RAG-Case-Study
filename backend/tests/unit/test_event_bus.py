import asyncio

import pytest

from app.core.events import EventType
from app.runs.event_bus import EventBus
from app.storage.db import Database
from app.storage.models import Run
from app.storage.types import utcnow


async def _make_run(db: Database, run_id: str) -> None:
    async with db.session() as session:
        session.add(Run(id=run_id, kind="demo", status="running", params={}, created_at=utcnow()))
        await session.commit()


async def _collect(bus: EventBus, run_id: str, after: int = 0) -> list[int]:
    return [event.seq async for event in bus.subscribe(run_id, after)]


async def test_live_subscriber_receives_everything_in_order(db: Database) -> None:
    await _make_run(db, "run_a")
    bus = EventBus(db, flush_interval=0.05)
    await bus.start()
    bus.open("run_a")
    collector = asyncio.create_task(_collect(bus, "run_a"))
    await asyncio.sleep(0)
    await bus.publish("run_a", EventType.RUN_STARTED)
    await bus.publish("run_a", EventType.STAGE_STARTED, "chunk")
    await bus.publish("run_a", EventType.RUN_COMPLETED, data={"result": {}})
    assert await asyncio.wait_for(collector, 2) == [1, 2, 3]
    await bus.stop()


async def test_late_subscriber_replays_from_memory_and_resumes_after_seq(db: Database) -> None:
    await _make_run(db, "run_b")
    bus = EventBus(db)
    bus.open("run_b")
    for _ in range(3):
        await bus.publish("run_b", EventType.LOG, data={"message": "x"})
    await bus.publish("run_b", EventType.RUN_COMPLETED)
    assert await _collect(bus, "run_b") == [1, 2, 3, 4]
    assert await _collect(bus, "run_b", after=2) == [3, 4]


async def test_evicted_runs_replay_from_the_database(db: Database) -> None:
    bus = EventBus(db, retain_finished=1)
    for run_id in ("run_c", "run_d"):
        await _make_run(db, run_id)
        bus.open(run_id)
        await bus.publish(run_id, EventType.RUN_STARTED)
        await bus.publish(run_id, EventType.RUN_FAILED, data={"error": "boom"})
    # run_c was evicted from memory when run_d finished; its events come from SQLite now.
    assert "run_c" not in bus._channels
    assert await _collect(bus, "run_c") == [1, 2]


async def test_publishing_after_the_terminal_event_is_rejected(db: Database) -> None:
    await _make_run(db, "run_e")
    bus = EventBus(db)
    await bus.publish("run_e", EventType.RUN_COMPLETED)
    with pytest.raises(RuntimeError):
        await bus.publish("run_e", EventType.LOG)
