"""Typed view of llm/registry.yaml."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator

ProviderKind = Literal[
    "ollama", "groq", "google_genai", "openai_compatible", "voyage", "jina", "cohere"
]
DiscoveryKind = Literal["ollama", "openai_models", "gemini", "openrouter", "none"]
ModelType = Literal["chat", "embedding", "rerank", "other"]
Tier = Literal["local", "free", "free_credits", "free_tokens", "trial", "varies"]
Service = Literal["chat", "embeddings", "rerank"]


class UnknownProviderError(KeyError):
    def __init__(self, provider_id: str) -> None:
        super().__init__(provider_id)
        self.provider_id = provider_id

    def __str__(self) -> str:
        return f"Unknown provider '{self.provider_id}'"


def _default_services() -> list[Service]:
    return ["chat"]


class ProviderLimits(BaseModel):
    rpm: int | None = Field(None, description="Requests per minute")
    rpd: int | None = Field(None, description="Requests per day")
    tpm: int | None = Field(None, description="Tokens per minute")


class CatalogModel(BaseModel):
    id: str
    type: ModelType = "chat"
    recommended: bool = False
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = None
    notes: str | None = None


class ProviderConfig(BaseModel):
    id: str
    name: str
    kind: ProviderKind
    egress: Literal["local", "cloud"]
    tier: Tier
    env_key: str | None = None
    base_url: str | None = None
    discovery: DiscoveryKind = "none"
    services: list[Service] = Field(default_factory=_default_services)
    optional: bool = False
    signup_url: str | None = None
    docs_url: str | None = None
    data_policy: str
    limits: ProviderLimits = Field(default_factory=ProviderLimits)
    headers: dict[str, str] = Field(default_factory=dict)
    models: list[CatalogModel] = Field(default_factory=list)

    def api_key(self) -> str | None:
        if not self.env_key:
            return None
        value = os.environ.get(self.env_key, "").strip()
        return value or None

    @property
    def configured(self) -> bool:
        return self.env_key is None or self.api_key() is not None

    def recommended_model(self, model_type: ModelType = "chat") -> str | None:
        typed = [m for m in self.models if m.type == model_type]
        for model in typed:
            if model.recommended:
                return model.id
        return typed[0].id if typed else None


class ProviderCatalog(BaseModel):
    version: int
    providers: dict[str, ProviderConfig]

    @model_validator(mode="before")
    @classmethod
    def _inject_ids(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("providers"), dict):
            data = {
                **data,
                "providers": {
                    pid: ({"id": pid, **cfg} if isinstance(cfg, dict) else cfg)
                    for pid, cfg in data["providers"].items()
                },
            }
        return data

    @classmethod
    def load(cls, path: Path) -> ProviderCatalog:
        return cls.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))

    def get(self, provider_id: str) -> ProviderConfig:
        try:
            return self.providers[provider_id]
        except KeyError:
            raise UnknownProviderError(provider_id) from None
