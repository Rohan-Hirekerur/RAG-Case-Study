"""Typed events streamed to the browser while a run executes."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class EventType(StrEnum):
    RUN_STARTED = "run.started"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    RUN_CANCELLED = "run.cancelled"
    STAGE_STARTED = "stage.started"
    STAGE_PROGRESS = "stage.progress"
    STAGE_ARTIFACT = "stage.artifact"
    STAGE_METRIC = "stage.metric"
    STAGE_COMPLETED = "stage.completed"
    LLM_TOKEN = "llm.token"
    GUARD_DECISION = "guard.decision"
    PROVIDER_RATE_LIMITED = "provider.rate_limited"
    LOG = "log"


TERMINAL_EVENT_TYPES: frozenset[EventType] = frozenset(
    {EventType.RUN_COMPLETED, EventType.RUN_FAILED, EventType.RUN_CANCELLED}
)


class RunEvent(BaseModel):
    """One event in a run's stream. ``seq`` starts at 1 and has no gaps within a run."""

    run_id: str
    seq: int = Field(ge=1)
    ts: datetime
    type: EventType
    stage: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)

    @property
    def is_terminal(self) -> bool:
        return self.type in TERMINAL_EVENT_TYPES
