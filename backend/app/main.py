"""FastAPI application factory and lifespan (startup/shutdown wiring)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import anyio
import httpx
import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.api import (
    routes_chunk,
    routes_documents,
    routes_misc,
    routes_parse,
    routes_providers,
    routes_registry,
    routes_runs,
    routes_status,
)
from app.api.deps import Services
from app.core.config import InvalidConfigError, RecipeNotFoundError
from app.eval.goldsets import GoldSetNotFoundError
from app.llm.cache import EmbeddingCache, ResponseCache, SqliteCache
from app.llm.catalog import ProviderCatalog, UnknownProviderError
from app.llm.gateway import LLMGateway
from app.llm.rate_limit import ProviderRateLimiter
from app.llm.service import ProviderService
from app.llm.usage import UsageStore
from app.logging_config import configure_logging
from app.pipelines.deps import PipelineDeps
from app.registry import UnknownComponentError, registry
from app.runs.event_bus import EventBus
from app.runs.handlers import default_handlers
from app.runs.manager import (
    RunKindNotAvailableError,
    RunManager,
    RunNotFoundError,
    validation_errors,
)
from app.services.content import ContentNotFoundError, ContentService
from app.services.documents import DocumentNotFoundError, DocumentService, InvalidUploadError
from app.services.workspaces import WorkspaceService
from app.settings import Settings, get_settings
from app.storage.artifacts import ArtifactNotFoundError, ArtifactStore
from app.storage.db import Database, run_migrations

log = structlog.get_logger(__name__)


def _lifespan(
    http_transport: httpx.AsyncBaseTransport | None,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings: Settings = app.state.settings
        for directory in (settings.data_dir, settings.artifacts_dir, settings.uploads_dir):
            directory.mkdir(parents=True, exist_ok=True)

        await anyio.to_thread.run_sync(run_migrations, settings.sync_database_url)
        db = Database(settings.resolved_database_url)
        http = httpx.AsyncClient(transport=http_transport, timeout=settings.provider_timeout_s)
        bus = EventBus(db)
        await bus.start()
        cache = SqliteCache(settings.cache_db_path)
        await cache.open()

        registry.discover("app.components")
        catalog = ProviderCatalog.load(settings.provider_catalog_path)
        usage = UsageStore(db)
        limiter = ProviderRateLimiter(catalog, usage)
        response_cache = ResponseCache(cache)
        embedding_cache = EmbeddingCache(cache)
        artifacts = ArtifactStore(settings.artifacts_dir, db)
        documents = DocumentService(db, settings)
        gateway = LLMGateway(settings, catalog, limiter, usage, response_cache)
        deps = PipelineDeps(
            settings=settings,
            registry=registry,
            artifacts=artifacts,
            documents=documents,
            embedding_cache=embedding_cache,
            gateway=gateway,
        )
        runs = RunManager(
            db, bus, default_handlers(deps), max_concurrent=settings.max_concurrent_runs
        )
        interrupted = await runs.mark_interrupted()
        workspaces = WorkspaceService(db)
        await workspaces.ensure_default()

        app.state.services = Services(
            settings=settings,
            db=db,
            http=http,
            bus=bus,
            runs=runs,
            registry=registry,
            catalog=catalog,
            providers=ProviderService(settings, catalog, http, usage, limiter),
            artifacts=artifacts,
            content=ContentService(settings.content_dir),
            workspaces=workspaces,
            cache=cache,
            response_cache=response_cache,
            embedding_cache=embedding_cache,
            documents=documents,
            gateway=gateway,
        )
        log.info(
            "startup.complete",
            components=len(registry),
            providers=len(catalog.providers),
            interrupted_runs=interrupted,
            privacy_mode=settings.privacy_mode,
        )
        try:
            yield
        finally:
            await runs.shutdown()
            await bus.stop()
            await cache.close()
            await http.aclose()
            await db.dispose()
            log.info("shutdown.complete")

    return lifespan


def _error(status_code: int, detail: object) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


def _register_error_handlers(app: FastAPI) -> None:
    not_found = (
        UnknownComponentError,
        UnknownProviderError,
        RunNotFoundError,
        ContentNotFoundError,
        ArtifactNotFoundError,
        DocumentNotFoundError,
        GoldSetNotFoundError,
        RecipeNotFoundError,
    )
    for exc_type in not_found:

        @app.exception_handler(exc_type)
        async def _not_found(_request: Request, exc: Exception) -> JSONResponse:
            return _error(404, str(exc))

    for bad_request in (RunKindNotAvailableError, InvalidUploadError):

        @app.exception_handler(bad_request)
        async def _bad_request(_request: Request, exc: Exception) -> JSONResponse:
            return _error(400, str(exc))

    @app.exception_handler(InvalidConfigError)
    async def _invalid_config(_request: Request, exc: InvalidConfigError) -> JSONResponse:
        return _error(422, str(exc))

    @app.exception_handler(ValidationError)
    async def _invalid_params(_request: Request, exc: ValidationError) -> JSONResponse:
        return _error(422, validation_errors(exc))


def create_app(
    settings: Settings | None = None, *, http_transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    app = FastAPI(
        title="RAG Playground API",
        version=settings.app_version,
        description="Backend for the interactive RAG case-study playground.",
        lifespan=_lifespan(http_transport),
    )
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for router in (
        routes_status.router,
        routes_registry.router,
        routes_providers.router,
        routes_runs.router,
        routes_documents.router,
        routes_parse.router,
        routes_chunk.router,
        routes_misc.router,
    ):
        app.include_router(router, prefix="/api")
    _register_error_handlers(app)
    return app


app = create_app()
