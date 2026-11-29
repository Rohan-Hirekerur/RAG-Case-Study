"""Ask each provider which models it currently offers."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.llm.catalog import ModelType, ProviderConfig

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class DiscoveryError(Exception):
    pass


class DiscoveredModel(BaseModel):
    id: str
    type: ModelType = "chat"
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = None
    details: dict[str, Any] = Field(default_factory=dict)


def guess_model_type(model_id: str) -> ModelType:
    lowered = model_id.lower()
    if "rerank" in lowered:
        return "rerank"
    if "embed" in lowered:
        return "embedding"
    if any(word in lowered for word in ("whisper", "tts", "orpheus", "playai", "distil-")):
        return "other"
    return "chat"


async def discover(
    provider: ProviderConfig,
    client: httpx.AsyncClient,
    *,
    ollama_base_url: str,
    timeout: float,
) -> list[DiscoveredModel]:
    match provider.discovery:
        case "ollama":
            return await _discover_ollama(client, ollama_base_url.rstrip("/"), timeout)
        case "openai_models":
            return await _discover_openai_models(client, provider, timeout)
        case "gemini":
            return await _discover_gemini(client, provider, timeout)
        case "openrouter":
            return await _discover_openrouter(client, provider, timeout)
        case _:
            return []


async def _discover_ollama(
    client: httpx.AsyncClient, base_url: str, timeout: float
) -> list[DiscoveredModel]:
    response = await client.get(f"{base_url}/api/tags", timeout=timeout)
    response.raise_for_status()
    models: list[DiscoveredModel] = []
    for entry in response.json().get("models", []):
        name = entry.get("name") or entry.get("model")
        if not name:
            continue
        capabilities = await _ollama_capabilities(client, base_url, name, timeout)
        if capabilities is None:
            model_type = guess_model_type(name)
            capabilities = []
        elif "embedding" in capabilities and "completion" not in capabilities:
            model_type = "embedding"
        else:
            model_type = "chat"
        details = entry.get("details") or {}
        models.append(
            DiscoveredModel(
                id=name,
                type=model_type,
                capabilities=[c for c in capabilities if c not in ("completion", "embedding")],
                details={
                    "size_bytes": entry.get("size"),
                    "family": details.get("family"),
                    "parameter_size": details.get("parameter_size"),
                    "quantization": details.get("quantization_level"),
                },
            )
        )
    return models


async def _ollama_capabilities(
    client: httpx.AsyncClient, base_url: str, name: str, timeout: float
) -> list[str] | None:
    try:
        response = await client.post(f"{base_url}/api/show", json={"model": name}, timeout=timeout)
        response.raise_for_status()
        capabilities = response.json().get("capabilities")
    except (httpx.HTTPError, ValueError):
        return None
    return list(capabilities) if isinstance(capabilities, list) else None


def _require_key(provider: ProviderConfig) -> str:
    key = provider.api_key()
    if not key:
        raise DiscoveryError(f"{provider.env_key} is not set")
    return key


async def _discover_openai_models(
    client: httpx.AsyncClient, provider: ProviderConfig, timeout: float
) -> list[DiscoveredModel]:
    if not provider.base_url:
        raise DiscoveryError("Provider has no base_url")
    response = await client.get(
        f"{provider.base_url.rstrip('/')}/models",
        headers={"Authorization": f"Bearer {_require_key(provider)}"},
        timeout=timeout,
    )
    response.raise_for_status()
    models = []
    for entry in response.json().get("data", []):
        if entry.get("active") is False or not entry.get("id"):
            continue
        models.append(
            DiscoveredModel(
                id=entry["id"],
                type=guess_model_type(entry["id"]),
                context_window=entry.get("context_window") or entry.get("context_length"),
            )
        )
    return models


async def _discover_gemini(
    client: httpx.AsyncClient, provider: ProviderConfig, timeout: float
) -> list[DiscoveredModel]:
    response = await client.get(
        GEMINI_MODELS_URL,
        params={"pageSize": 1000},
        headers={"x-goog-api-key": _require_key(provider)},
        timeout=timeout,
    )
    response.raise_for_status()
    models = []
    for entry in response.json().get("models", []):
        methods = entry.get("supportedGenerationMethods", [])
        if "embedContent" in methods or "batchEmbedContents" in methods:
            model_type: ModelType = "embedding"
        elif "generateContent" in methods:
            model_type = "chat"
        else:
            model_type = "other"
        models.append(
            DiscoveredModel(
                id=entry["name"].removeprefix("models/"),
                type=model_type,
                context_window=entry.get("inputTokenLimit"),
                details={"display_name": entry.get("displayName")},
            )
        )
    return models


async def _discover_openrouter(
    client: httpx.AsyncClient, provider: ProviderConfig, timeout: float
) -> list[DiscoveredModel]:
    base_url = (provider.base_url or "https://openrouter.ai/api/v1").rstrip("/")
    response = await client.get(f"{base_url}/models", timeout=timeout)  # public endpoint
    response.raise_for_status()
    models = []
    for entry in response.json().get("data", []):
        model_id = entry.get("id", "")
        if not model_id.endswith(":free"):
            continue
        modalities = (entry.get("architecture") or {}).get("input_modalities") or []
        models.append(
            DiscoveredModel(
                id=model_id,
                type="chat",
                capabilities=["vision"] if "image" in modalities else [],
                context_window=entry.get("context_length"),
                details={"name": entry.get("name")},
            )
        )
    return models
