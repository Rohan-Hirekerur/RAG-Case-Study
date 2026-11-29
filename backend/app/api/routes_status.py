"""Liveness and dependency status."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import ServicesDep
from app.llm.service import describe_error

router = APIRouter(tags=["status"])


class HealthResponse(BaseModel):
    status: str


class DependencyCheck(BaseModel):
    name: str
    ok: bool
    detail: str | None = None
    latency_ms: float | None = None


class AppStatus(BaseModel):
    app: str
    version: str
    environment: str
    privacy_mode: bool
    time: datetime
    components: int
    checks: list[DependencyCheck]


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Cheap liveness probe (used by the container health check)."""
    return HealthResponse(status="ok")


async def _check(
    name: str, probe: Callable[[], Awaitable[str | None]], timeout: float
) -> DependencyCheck:
    started = time.perf_counter()
    try:
        detail = await asyncio.wait_for(probe(), timeout=timeout)
        ok = True
    except Exception as exc:  # any failure means the dependency is unavailable
        detail, ok = (
            describe_error(exc) if not isinstance(exc, TimeoutError) else "Timed out",
            False,
        )
    return DependencyCheck(
        name=name, ok=ok, detail=detail, latency_ms=round((time.perf_counter() - started) * 1000, 1)
    )


@router.get("/status", response_model=AppStatus)
async def status(services: ServicesDep) -> AppStatus:
    """Configuration summary plus checks of the database, Chroma and Ollama."""
    settings = services.settings
    http = services.http

    async def database() -> str | None:
        await services.db.ping()
        return "SQLite"

    async def chroma() -> str | None:
        response = await http.get(f"{settings.chroma_url}/api/v2/heartbeat")
        response.raise_for_status()
        return "Heartbeat OK"

    async def ollama() -> str | None:
        response = await http.get(f"{settings.ollama_base_url.rstrip('/')}/api/version")
        response.raise_for_status()
        return f"Ollama {response.json().get('version', '?')}"

    timeout = settings.status_timeout_s
    checks = await asyncio.gather(
        _check("database", database, timeout),
        _check("chroma", chroma, timeout),
        _check("ollama", ollama, timeout),
    )
    return AppStatus(
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        privacy_mode=settings.privacy_mode,
        time=datetime.now(UTC),
        components=len(services.registry),
        checks=list(checks),
    )
