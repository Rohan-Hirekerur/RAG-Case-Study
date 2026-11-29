"""One entry point for chat generation: choose a provider, respect quotas, cache, stream.

Pipelines never build chat models themselves. The gateway resolves "auto" to a configured
provider, applies the rate limiter, records usage, replays cached temperature-0 responses, and
streams tokens to a callback so the UI can show them live.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import structlog
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel

from app.llm.cache import ResponseCache
from app.llm.catalog import ProviderCatalog, ProviderConfig
from app.llm.factory import create_chat_model, message_text
from app.llm.rate_limit import ProviderRateLimiter
from app.llm.service import describe_error, is_rate_limit_error
from app.llm.usage import UsageStore
from app.settings import Settings

log = structlog.get_logger(__name__)

# "auto" prefers fast free cloud tiers, then falls back to the local model.
AUTO_PREFERENCE = ["groq", "gemini", "cerebras", "openrouter", "github_models", "mistral", "ollama"]
# Vision tasks prefer providers whose free tier includes image input.
VISION_PREFERENCE = ["gemini", "openrouter", "ollama"]

#: A chat message. ``content`` is text, or a list of LangChain content blocks (text and images).
Message = dict[str, Any]


class GenerationError(RuntimeError):
    pass


class ChatFactory(Protocol):
    def __call__(
        self,
        provider: ProviderConfig,
        model_id: str,
        *,
        ollama_base_url: str,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        timeout: float = 90.0,
        reasoning: bool | None = None,
    ) -> BaseChatModel: ...


class ResolvedModel(BaseModel):
    provider: str
    provider_name: str
    model: str
    egress: str


class ChatOutcome(BaseModel):
    text: str
    provider: str
    model: str
    latency_ms: float
    ttft_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached: bool = False
    reasoning: str = ""
    finish_reason: str | None = None

    @property
    def hit_token_limit(self) -> bool:
        return self.finish_reason in ("length", "max_tokens", "MAX_TOKENS")


TokenSink = Callable[[str], Awaitable[None]]


class LLMGateway:
    def __init__(
        self,
        settings: Settings,
        catalog: ProviderCatalog,
        limiter: ProviderRateLimiter,
        usage: UsageStore,
        response_cache: ResponseCache | None,
        chat_factory: ChatFactory = create_chat_model,
    ) -> None:
        self.settings = settings
        self.catalog = catalog
        self.limiter = limiter
        self.usage = usage
        self.response_cache = response_cache
        self.chat_factory = chat_factory

    def _usable(self, provider: ProviderConfig) -> str | None:
        """None if the provider can be used for chat, otherwise the reason it can't."""
        if "chat" not in provider.services:
            return f"{provider.name} does not offer chat models"
        if self.settings.privacy_mode and provider.egress == "cloud":
            return f"Privacy mode is on, so {provider.name} (cloud) is blocked"
        if not provider.configured:
            return f"{provider.name} needs {provider.env_key} in .env"
        return None

    def resolve(self, provider_id: str = "auto", model: str = "") -> ResolvedModel:
        if provider_id in ("", "auto"):
            ordered = [p for p in AUTO_PREFERENCE if p in self.catalog.providers]
            ordered += [p for p in self.catalog.providers if p not in ordered]
            for candidate in ordered:
                config = self.catalog.providers[candidate]
                if self._usable(config) is None and config.recommended_model("chat"):
                    provider_id = candidate
                    break
            else:
                raise GenerationError("No chat provider is available. Add a key or start Ollama.")
        provider = self.catalog.get(provider_id)
        reason = self._usable(provider)
        if reason:
            raise GenerationError(reason)
        model_id = model.strip() or provider.recommended_model("chat")
        if not model_id:
            raise GenerationError(f"{provider.name} has no default chat model; choose one")
        return ResolvedModel(
            provider=provider.id,
            provider_name=provider.name,
            model=model_id,
            egress=provider.egress,
        )

    def resolve_vision(self, provider_id: str = "auto", model: str = "") -> ResolvedModel:
        """Like ``resolve``, but only providers and models that accept images."""

        def vision_model(provider: ProviderConfig) -> str | None:
            return next(
                (m.id for m in provider.models if m.type == "chat" and "vision" in m.capabilities),
                None,
            )

        if provider_id in ("", "auto"):
            ordered = [p for p in VISION_PREFERENCE if p in self.catalog.providers]
            ordered += [p for p in self.catalog.providers if p not in ordered]
            for candidate in ordered:
                config = self.catalog.providers[candidate]
                if self._usable(config) is None and vision_model(config):
                    provider_id = candidate
                    break
            else:
                raise GenerationError(
                    "No vision model is available. Add a Gemini key or start Ollama with gemma4."
                )
        provider = self.catalog.get(provider_id)
        chosen = model.strip() or vision_model(provider) or ""
        if not chosen:
            raise GenerationError(f"{provider.name} has no curated vision model; choose one")
        return self.resolve(provider_id, chosen)

    async def stream(
        self,
        resolved: ResolvedModel,
        messages: list[Message],
        *,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        reasoning: bool | None = None,
        on_token: TokenSink | None = None,
        on_reasoning: TokenSink | None = None,
    ) -> ChatOutcome:
        provider = self.catalog.get(resolved.provider)
        params: dict[str, Any] = {"temperature": temperature, "max_tokens": max_tokens}
        if reasoning is not None:
            params["reasoning"] = reasoning
        cache_key = ResponseCache.make_key(resolved.provider, resolved.model, messages, params)
        use_cache = self.response_cache is not None and temperature == 0
        started = time.perf_counter()

        if use_cache and self.response_cache is not None:
            hit = await self.response_cache.get(cache_key)
            if hit is not None:
                text = str(hit.get("text", ""))
                if on_token:
                    for piece in _replay_pieces(text):
                        await on_token(piece)
                return ChatOutcome(
                    text=text,
                    provider=resolved.provider,
                    model=resolved.model,
                    latency_ms=round((time.perf_counter() - started) * 1000, 1),
                    ttft_ms=0.0,
                    input_tokens=hit.get("input_tokens"),
                    output_tokens=hit.get("output_tokens"),
                    cached=True,
                    reasoning=str(hit.get("reasoning") or ""),
                    finish_reason=hit.get("finish_reason"),
                )

        await self.limiter.acquire(provider.id)
        timeout = (
            self.settings.local_llm_timeout_s
            if provider.egress == "local"
            else self.settings.provider_timeout_s
        )
        chat = self.chat_factory(
            provider,
            resolved.model,
            ollama_base_url=self.settings.ollama_base_url,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            reasoning=reasoning,
        )
        lc_messages = [(m["role"], m["content"]) for m in messages]
        text_parts: list[str] = []
        reasoning_parts: list[str] = []
        ttft_ms: float | None = None
        aggregate: Any = None
        started = time.perf_counter()
        try:
            async for chunk in chat.astream(lc_messages):
                piece = message_text(chunk)
                aggregate = chunk if aggregate is None else aggregate + chunk
                thought = str(
                    (getattr(chunk, "additional_kwargs", None) or {}).get("reasoning_content", "")
                )
                if thought:
                    reasoning_parts.append(thought)
                    if on_reasoning:
                        await on_reasoning(thought)
                if piece:
                    if ttft_ms is None:
                        ttft_ms = round((time.perf_counter() - started) * 1000, 1)
                    text_parts.append(piece)
                    if on_token:
                        await on_token(piece)
        except Exception as exc:  # provider SDKs raise many unrelated exception types
            await self.usage.record(provider.id, rate_limited=is_rate_limit_error(exc))
            log.info(
                "llm.stream_failed", provider=provider.id, model=resolved.model, error=str(exc)
            )
            raise GenerationError(
                f"{provider.name} ({resolved.model}) failed: {describe_error(exc)}"
            ) from exc

        usage = getattr(aggregate, "usage_metadata", None) or {}
        input_tokens = int(usage.get("input_tokens") or 0) or None
        output_tokens = int(usage.get("output_tokens") or 0) or None
        await self.usage.record(
            provider.id, input_tokens=input_tokens or 0, output_tokens=output_tokens or 0
        )
        text = "".join(text_parts)
        metadata = getattr(aggregate, "response_metadata", None) or {}
        finish_reason = metadata.get("done_reason") or metadata.get("finish_reason")
        thoughts = "".join(reasoning_parts)
        if use_cache and self.response_cache is not None and text:
            await self.response_cache.put(
                cache_key,
                resolved.provider,
                resolved.model,
                {
                    "text": text,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "reasoning": thoughts,
                    "finish_reason": finish_reason,
                },
            )
        return ChatOutcome(
            text=text,
            provider=resolved.provider,
            model=resolved.model,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
            ttft_ms=ttft_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            reasoning=thoughts,
            finish_reason=str(finish_reason) if finish_reason else None,
        )


def _replay_pieces(text: str) -> list[str]:
    """Split a cached answer into word-sized pieces so the UI still renders it progressively."""
    pieces: list[str] = []
    current = ""
    for char in text:
        current += char
        if char.isspace():
            pieces.append(current)
            current = ""
    if current:
        pieces.append(current)
    return pieces
