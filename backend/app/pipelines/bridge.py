"""The event bridge: LangGraph nodes write UI events; the bridge forwards them to the run.

Nodes call ``emit(...)`` (a thin wrapper around LangGraph's ``get_stream_writer()``), so they
stay free of run-manager details. ``run_graph`` streams the graph with the ``custom`` and
``values`` modes, publishes every custom event on the run's SSE stream, and returns the final
state.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from langgraph.config import get_stream_writer
from langgraph.graph.state import CompiledStateGraph

from app.core.events import EventType
from app.runs.manager import RunContext


def emit(type_: EventType, stage: str | None = None, data: Mapping[str, Any] | None = None) -> None:
    get_stream_writer()({"type": type_.value, "stage": stage, "data": dict(data or {})})


def emit_token(stage: str, text: str, channel: str = "answer") -> None:
    """Stream generated text. ``channel`` is "answer", or "reasoning" for a model's thinking."""
    data = {"text": text} if channel == "answer" else {"text": text, "channel": channel}
    emit(EventType.LLM_TOKEN, stage, data)


def emit_metric(stage: str, name: str, value: float, unit: str | None = None) -> None:
    emit(EventType.STAGE_METRIC, stage, {"name": name, "value": value, "unit": unit})


class StageTimer:
    """Yielded by ``stage()``; nodes set ``cached`` or add ``extra`` completion data."""

    def __init__(self) -> None:
        self.started = time.perf_counter()
        self.cached = False
        self.extra: dict[str, Any] = {}

    @property
    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self.started) * 1000, 1)


@asynccontextmanager
async def stage(name: str, **started_data: Any) -> AsyncIterator[StageTimer]:
    """Emit stage.started, run the body, then emit the duration metric and stage.completed."""
    emit(EventType.STAGE_STARTED, name, started_data)
    timer = StageTimer()
    yield timer
    duration = timer.elapsed_ms
    emit_metric(name, "duration_ms", duration, "ms")
    emit(
        EventType.STAGE_COMPLETED,
        name,
        {"duration_ms": duration, "cached": timer.cached, **timer.extra},
    )


def skip_stage(name: str, reason: str, arrives_in_phase: int | None = None) -> None:
    """A stage this pipeline doesn't use. The Inspector still shows it, with the reason."""
    emit(EventType.STAGE_STARTED, name, {})
    emit(
        EventType.STAGE_COMPLETED,
        name,
        {"duration_ms": 0, "skipped": True, "reason": reason, "phase": arrives_in_phase},
    )


async def run_graph(
    graph: CompiledStateGraph[Any, Any, Any, Any], state: Mapping[str, Any], ctx: RunContext
) -> dict[str, Any]:
    final: dict[str, Any] = dict(state)
    async for mode, chunk in graph.astream(dict(state), stream_mode=["custom", "values"]):
        if mode == "custom" and isinstance(chunk, dict) and "type" in chunk:
            await ctx.emit(EventType(chunk["type"]), chunk.get("stage"), chunk.get("data"))
        elif mode == "values" and isinstance(chunk, dict):
            final = chunk
    return final
