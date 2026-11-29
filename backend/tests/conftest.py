"""Shared fixtures: isolated settings, a migrated database, and an in-process API client."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI

from app.llm.catalog import ProviderCatalog
from app.main import create_app
from app.settings import Settings
from app.storage.db import Database, run_migrations

PROVIDER_ENV_KEYS = [
    "GROQ_API_KEY",
    "GOOGLE_API_KEY",
    "OPENROUTER_API_KEY",
    "GITHUB_TOKEN",
    "HF_TOKEN",
    "VOYAGE_API_KEY",
    "JINA_API_KEY",
    "COHERE_API_KEY",
    "MISTRAL_API_KEY",
    "CEREBRAS_API_KEY",
]


@pytest.fixture(autouse=True)
def _no_provider_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never use real provider keys unless they set one explicitly."""
    for key in PROVIDER_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    content = tmp_path / "content"
    (content / "stages").mkdir(parents=True)
    (content / "stages" / "chunk.md").write_text(
        "---\ntitle: Chunking\nsummary: Split documents.\nphase: 3\n---\n"
        "# Chunking\n\nBody text.\n",
        encoding="utf-8",
    )
    (content / "home.md").write_text("# Welcome\n\nNo frontmatter here.\n", encoding="utf-8")
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        content_dir=content,
        samples_dir=tmp_path / "samples",
        recipes_dir=tmp_path / "recipes",
        # Unroutable ports: status checks fail fast instead of touching real services.
        chroma_host="127.0.0.1",
        chroma_port=9,
        ollama_base_url="http://127.0.0.1:9",
        privacy_mode=False,
        status_timeout_s=1.0,
        discovery_timeout_s=1.0,
    )


@pytest.fixture
async def db(settings: Settings) -> AsyncIterator[Database]:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    run_migrations(settings.sync_database_url)
    database = Database(settings.resolved_database_url)
    yield database
    await database.dispose()


@pytest.fixture
def catalog(settings: Settings) -> ProviderCatalog:
    return ProviderCatalog.load(settings.provider_catalog_path)


@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    async with LifespanManager(application, startup_timeout=30, shutdown_timeout=30) as manager:
        yield manager.app  # type: ignore[misc]


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
