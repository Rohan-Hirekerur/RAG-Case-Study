"""Provider status (configured? reachable? which models?) and connectivity tests."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Literal

import httpx
import structlog
from pydantic import BaseModel, Field

from app.llm.catalog import CatalogModel, ModelType, ProviderCatalog, ProviderConfig, ProviderLimits
from app.llm.discovery import DiscoveredModel, DiscoveryError, discover
from app.llm.factory import UnsupportedProviderError, create_chat_model, message_text
from app.llm.rate_limit import DailyQuotaExceededError, ProviderRateLimiter
from app.llm.usage import UsageStore, UsageToday
from app.settings import Settings

log = structlog.get_logger(__name__)

ProviderState = Literal["ready", "not_configured", "unreachable", "blocked_by_privacy"]


class ModelInfo(BaseModel):
    id: str
    type: ModelType
    recommended: bool = False
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = None
    notes: str | None = None
    curated: bool = Field(description="Listed in the curated catalogue")
    available: bool | None = Field(
        None, description="True if the provider lists it now, False if not, None if unknown"
    )


class ProviderStatus(BaseModel):
    id: str
    name: str
    kind: str
    egress: Literal["local", "cloud"]
    tier: str
    services: list[str]
    optional: bool
    state: ProviderState
    message: str | None = None
    env_key: str | None = None
    configured: bool
    reachable: bool | None = None
    data_policy: str
    signup_url: str | None = None
    docs_url: str | None = None
    limits: ProviderLimits
    usage_today: UsageToday
    models: list[ModelInfo]
    checked_at: datetime | None = None


class ProviderTestRequest(BaseModel):
    model: str | None = Field(
        None, description="Model id; defaults to the provider's recommended model"
    )
    prompt: str | None = Field(None, max_length=2000)


class ProviderTestResult(BaseModel):
    ok: bool
    provider: str
    model: str | None = None
    latency_ms: float | None = None
    reply: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None


def describe_error(exc: BaseException) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code} from {exc.request.url.host}"
    if isinstance(exc, httpx.ConnectError):
        return f"Cannot connect ({exc.request.url.host if exc.request else 'host'})"
    if isinstance(exc, httpx.TimeoutException):
        return "Timed out"
    text = str(exc).strip() or type(exc).__name__
    return text if len(text) <= 300 else text[:297] + "..."


def is_rate_limit_error(exc: BaseException) -> bool:
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    return status == 429 or "rate limit" in str(exc).lower() or "429" in str(exc)


def merge_models(
    curated: list[CatalogModel], discovered: list[DiscoveredModel] | None
) -> list[ModelInfo]:
    found = {m.id: m for m in discovered or []}
    merged: list[ModelInfo] = []
    for model in curated:
        live = found.pop(model.id, None)
        merged.append(
            ModelInfo(
                id=model.id,
                type=model.type,
                recommended=model.recommended,
                capabilities=sorted(
                    set(model.capabilities) | set(live.capabilities if live else [])
                ),
                context_window=model.context_window or (live.context_window if live else None),
                notes=model.notes,
                curated=True,
                available=None if discovered is None else live is not None,
            )
        )
    for live in sorted(found.values(), key=lambda m: m.id):
        merged.append(
            ModelInfo(
                id=live.id,
                type=live.type,
                capabilities=live.capabilities,
                context_window=live.context_window,
                curated=False,
                available=True,
            )
        )
    return merged


class ProviderService:
    def __init__(
        self,
        settings: Settings,
        catalog: ProviderCatalog,
        http: httpx.AsyncClient,
        usage: UsageStore,
        limiter: ProviderRateLimiter,
    ) -> None:
        self.settings = settings
        self.catalog = catalog
        self.http = http
        self.usage = usage
        self.limiter = limiter
        self._discovery: dict[
            str, tuple[float, datetime, list[DiscoveredModel] | None, str | None]
        ] = {}

    def _blocked(self, provider: ProviderConfig) -> bool:
        return self.settings.privacy_mode and provider.egress == "cloud"

    async def _discover_cached(
        self, provider: ProviderConfig, refresh: bool
    ) -> tuple[list[DiscoveredModel] | None, str | None, datetime]:
        cached = self._discovery.get(provider.id)
        if cached and not refresh and time.monotonic() - cached[0] < self.settings.discovery_ttl_s:
            return cached[2], cached[3], cached[1]
        checked_at = datetime.now(UTC)
        try:
            models: list[DiscoveredModel] | None = await discover(
                provider,
                self.http,
                ollama_base_url=self.settings.ollama_base_url,
                timeout=self.settings.discovery_timeout_s,
            )
            error = None
        except (httpx.HTTPError, DiscoveryError, ValueError, KeyError) as exc:
            models, error = None, describe_error(exc)
            log.info("provider.discovery_failed", provider=provider.id, error=error)
        self._discovery[provider.id] = (time.monotonic(), checked_at, models, error)
        return models, error, checked_at

    async def status(self, provider_id: str, refresh: bool = False) -> ProviderStatus:
        provider = self.catalog.get(provider_id)
        usage = await self.usage.today(provider.id)
        discovered: list[DiscoveredModel] | None = None
        reachable: bool | None = None
        message: str | None = None
        checked_at: datetime | None = None

        if self._blocked(provider):
            state: ProviderState = "blocked_by_privacy"
            message = "Privacy mode is on: cloud providers are disabled."
        elif not provider.configured:
            state = "not_configured"
            message = f"Add {provider.env_key} to .env to enable this provider."
        elif provider.discovery == "none":
            state = "ready"
            message = "Configured. Use Test to confirm the key works."
        else:
            discovered, error, checked_at = await self._discover_cached(provider, refresh)
            reachable = error is None
            state = "ready" if reachable else "unreachable"
            message = error

        return ProviderStatus(
            id=provider.id,
            name=provider.name,
            kind=provider.kind,
            egress=provider.egress,
            tier=provider.tier,
            services=list(provider.services),
            optional=provider.optional,
            state=state,
            message=message,
            env_key=provider.env_key,
            configured=provider.configured,
            reachable=reachable,
            data_policy=provider.data_policy,
            signup_url=provider.signup_url,
            docs_url=provider.docs_url,
            limits=provider.limits,
            usage_today=usage,
            models=merge_models(provider.models, discovered),
            checked_at=checked_at,
        )

    async def statuses(self, refresh: bool = False) -> list[ProviderStatus]:
        return list(
            await asyncio.gather(*(self.status(pid, refresh) for pid in self.catalog.providers))
        )

    def _default_chat_model(self, provider: ProviderConfig) -> str | None:
        recommended = provider.recommended_model("chat")
        if recommended:
            return recommended
        cached = self._discovery.get(provider.id)
        if cached and cached[2]:
            chat = [m.id for m in cached[2] if m.type == "chat"]
            return chat[0] if chat else None
        return None

    async def test(self, provider_id: str, request: ProviderTestRequest) -> ProviderTestResult:
        provider = self.catalog.get(provider_id)
        if "chat" not in provider.services:
            return ProviderTestResult(
                ok=False,
                provider=provider.id,
                error=(
                    "This provider offers embeddings and reranking only; "
                    "those are tested from their labs."
                ),
            )
        if self._blocked(provider):
            return ProviderTestResult(ok=False, provider=provider.id, error="Privacy mode is on.")
        if not provider.configured:
            return ProviderTestResult(
                ok=False, provider=provider.id, error=f"{provider.env_key} is not set in .env"
            )
        model_id = request.model or self._default_chat_model(provider)
        if not model_id:
            return ProviderTestResult(ok=False, provider=provider.id, error="No chat model to test")

        try:
            await self.limiter.acquire(provider.id)
            chat = create_chat_model(
                provider,
                model_id,
                ollama_base_url=self.settings.ollama_base_url,
                temperature=0.0,
                max_tokens=256,
                timeout=self.settings.provider_timeout_s,
            )
        except (DailyQuotaExceededError, UnsupportedProviderError) as exc:
            return ProviderTestResult(
                ok=False, provider=provider.id, model=model_id, error=str(exc)
            )

        started = time.perf_counter()
        try:
            reply = await chat.ainvoke(
                [
                    ("system", "You are a connectivity check. Answer in at most five words."),
                    ("human", request.prompt or "Reply with the single word OK."),
                ]
            )
        except Exception as exc:  # provider SDKs raise many unrelated exception types
            await self.usage.record(provider.id, rate_limited=is_rate_limit_error(exc))
            log.info("provider.test_failed", provider=provider.id, model=model_id, error=str(exc))
            return ProviderTestResult(
                ok=False,
                provider=provider.id,
                model=model_id,
                latency_ms=round((time.perf_counter() - started) * 1000, 1),
                error=describe_error(exc),
            )
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        usage = getattr(reply, "usage_metadata", None) or {}
        input_tokens = int(usage.get("input_tokens") or 0)
        output_tokens = int(usage.get("output_tokens") or 0)
        await self.usage.record(provider.id, input_tokens=input_tokens, output_tokens=output_tokens)
        return ProviderTestResult(
            ok=True,
            provider=provider.id,
            model=model_id,
            latency_ms=latency_ms,
            reply=message_text(reply).strip()[:500],
            input_tokens=input_tokens or None,
            output_tokens=output_tokens or None,
        )
