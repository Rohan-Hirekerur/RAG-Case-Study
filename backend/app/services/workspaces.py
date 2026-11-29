"""Workspaces group documents and saved recipes. Phase 0 keeps a single default workspace."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.ids import new_id
from app.storage.db import Database
from app.storage.models import Workspace
from app.storage.types import utcnow

DEFAULT_WORKSPACE_ID = "ws_default"


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=2000)


class WorkspaceInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    settings: dict[str, Any]
    created_at: datetime


class WorkspaceService:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def ensure_default(self) -> WorkspaceInfo:
        async with self.db.session() as session:
            row = await session.get(Workspace, DEFAULT_WORKSPACE_ID)
            if row is None:
                row = Workspace(
                    id=DEFAULT_WORKSPACE_ID,
                    name="Default workspace",
                    description="Documents and recipes for the case study.",
                    created_at=utcnow(),
                )
                session.add(row)
                await session.commit()
            return WorkspaceInfo.model_validate(row)

    async def list(self) -> list[WorkspaceInfo]:
        async with self.db.session() as session:
            rows = await session.scalars(select(Workspace).order_by(Workspace.created_at))
            return [WorkspaceInfo.model_validate(row) for row in rows]

    async def create(self, request: WorkspaceCreate) -> WorkspaceInfo:
        row = Workspace(
            id=new_id("ws"),
            name=request.name,
            description=request.description,
            created_at=utcnow(),
        )
        async with self.db.session() as session:
            session.add(row)
            await session.commit()
            return WorkspaceInfo.model_validate(row)
