"""Run lifecycle models. Every long operation (parse, ingest, query, eval…) is a run."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RunKind(StrEnum):
    DEMO = "demo"
    PARSE = "parse"
    CHUNK = "chunk"
    EMBED = "embed"
    INDEX = "index"
    INGEST = "ingest"
    QUERY = "query"
    EVAL = "eval"
    EXPERIMENT = "experiment"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


FINISHED_STATUSES: frozenset[RunStatus] = frozenset(
    {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}
)


class RunCreate(BaseModel):
    kind: RunKind
    params: dict[str, Any] = Field(default_factory=dict)
    workspace_id: str | None = None


class RunInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: RunKind
    status: RunStatus
    params: dict[str, Any]
    result: dict[str, Any] | None = None
    error: str | None = None
    workspace_id: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class RunKindInfo(BaseModel):
    kind: RunKind
    available: bool
    description: str
    phase: int
