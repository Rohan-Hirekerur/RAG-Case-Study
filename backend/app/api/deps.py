"""Service container stored on the app and the dependency that exposes it to routes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, Request

from app.llm.cache import EmbeddingCache, ResponseCache, SqliteCache
from app.llm.catalog import ProviderCatalog
from app.llm.gateway import LLMGateway
from app.llm.service import ProviderService
from app.registry import ComponentRegistry
from app.runs.event_bus import EventBus
from app.runs.manager import RunManager
from app.services.content import ContentService
from app.services.documents import DocumentService
from app.services.workspaces import WorkspaceService
from app.settings import Settings
from app.storage.artifacts import ArtifactStore
from app.storage.db import Database


@dataclass
class Services:
    settings: Settings
    db: Database
    http: httpx.AsyncClient
    bus: EventBus
    runs: RunManager
    registry: ComponentRegistry
    catalog: ProviderCatalog
    providers: ProviderService
    artifacts: ArtifactStore
    content: ContentService
    workspaces: WorkspaceService
    cache: SqliteCache
    response_cache: ResponseCache
    embedding_cache: EmbeddingCache
    documents: DocumentService
    gateway: LLMGateway


def get_services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(get_services)]
