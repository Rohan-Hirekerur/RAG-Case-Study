"""Workspaces and case-study content."""

from __future__ import annotations

from fastapi import APIRouter, status

from app.api.deps import ServicesDep
from app.services.content import ContentDoc, ContentEntry
from app.services.workspaces import WorkspaceCreate, WorkspaceInfo

router = APIRouter()


@router.get("/workspaces", response_model=list[WorkspaceInfo], tags=["workspaces"])
async def list_workspaces(services: ServicesDep) -> list[WorkspaceInfo]:
    return await services.workspaces.list()


@router.post(
    "/workspaces",
    response_model=WorkspaceInfo,
    status_code=status.HTTP_201_CREATED,
    tags=["workspaces"],
)
async def create_workspace(request: WorkspaceCreate, services: ServicesDep) -> WorkspaceInfo:
    return await services.workspaces.create(request)


@router.get("/content", response_model=list[ContentEntry], tags=["content"])
async def list_content(services: ServicesDep) -> list[ContentEntry]:
    return services.content.list()


@router.get("/content/{path:path}", response_model=ContentDoc, tags=["content"])
async def get_content(path: str, services: ServicesDep) -> ContentDoc:
    return services.content.get(path)
