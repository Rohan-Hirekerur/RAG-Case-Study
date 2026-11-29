"""Runs: start background work and stream its events (server-sent events)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Header, Query, status
from pydantic import BaseModel
from sse_starlette import EventSourceResponse, ServerSentEvent

from app.api.deps import ServicesDep
from app.core.events import RunEvent
from app.core.runs import RunCreate, RunInfo, RunKindInfo

router = APIRouter(tags=["runs"])


class CancelResult(BaseModel):
    cancelled: bool


@router.get("/run-kinds", response_model=list[RunKindInfo])
async def run_kinds(services: ServicesDep) -> list[RunKindInfo]:
    return services.runs.kinds()


@router.post("/runs", response_model=RunInfo, status_code=status.HTTP_202_ACCEPTED)
async def create_run(request: RunCreate, services: ServicesDep) -> RunInfo:
    return await services.runs.create(request)


@router.get("/runs", response_model=list[RunInfo])
async def list_runs(
    services: ServicesDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[RunInfo]:
    return await services.runs.list(limit)


@router.get("/runs/{run_id}", response_model=RunInfo)
async def get_run(run_id: str, services: ServicesDep) -> RunInfo:
    return await services.runs.get(run_id)


@router.post("/runs/{run_id}/cancel", response_model=CancelResult)
async def cancel_run(run_id: str, services: ServicesDep) -> CancelResult:
    return CancelResult(cancelled=await services.runs.cancel(run_id))


@router.get(
    "/runs/{run_id}/events",
    response_class=EventSourceResponse,
    responses={
        200: {
            "model": RunEvent,
            "description": "Server-sent events. Each message's data is one RunEvent as JSON.",
        }
    },
)
async def run_events(
    run_id: str,
    services: ServicesDep,
    last_event_id: Annotated[str | None, Header()] = None,
    after: Annotated[int | None, Query(ge=0, description="Replay events after this seq")] = None,
) -> EventSourceResponse:
    """Replays missed events, then streams live ones; the stream ends after the final event.

    Browsers reconnect automatically and send ``Last-Event-ID``, so nothing is lost on a dropped
    connection. Each message's data is one ``RunEvent`` as JSON.
    """
    await services.runs.get(run_id)  # 404 for unknown runs
    if after is not None:
        after_seq = after
    elif last_event_id and last_event_id.isdigit():
        after_seq = int(last_event_id)
    else:
        after_seq = 0

    async def stream() -> AsyncIterator[ServerSentEvent]:
        first = True
        async for event in services.bus.subscribe(run_id, after_seq):
            yield ServerSentEvent(
                data=event.model_dump_json(), id=str(event.seq), retry=3000 if first else None
            )
            first = False

    return EventSourceResponse(
        stream(), ping=15, headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )
