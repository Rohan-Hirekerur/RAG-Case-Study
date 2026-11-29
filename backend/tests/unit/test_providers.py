import httpx
import pytest

from app.llm.catalog import CatalogModel, ProviderCatalog
from app.llm.discovery import DiscoveredModel, guess_model_type
from app.llm.rate_limit import ProviderRateLimiter
from app.llm.service import ProviderService, ProviderTestRequest, merge_models
from app.llm.usage import UsageStore
from app.settings import Settings
from app.storage.db import Database


def _mock_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/tags"):
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "gemma4:e4b", "size": 1, "details": {"parameter_size": "4B"}},
                        {"name": "nomic-embed-text:latest", "size": 1, "details": {}},
                    ]
                },
            )
        if url.endswith("/api/show"):
            name = request.read().decode()
            caps = ["embedding"] if "nomic" in name else ["completion", "vision"]
            return httpx.Response(200, json={"capabilities": caps})
        if "openrouter.ai" in url:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "google/gemma-4-31b-it:free",
                            "context_length": 262144,
                            "architecture": {"input_modalities": ["text", "image"]},
                        },
                        {"id": "paid/model", "context_length": 1000},
                    ]
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_catalog_loads_and_every_provider_is_coherent(catalog: ProviderCatalog) -> None:
    assert {"ollama", "groq", "gemini", "openrouter"} <= set(catalog.providers)
    for provider in catalog.providers.values():
        assert provider.data_policy
        if provider.egress == "cloud":
            assert provider.env_key, f"{provider.id} needs an env_key"
        if provider.kind == "openai_compatible":
            assert provider.base_url, f"{provider.id} needs a base_url"
        if "chat" in provider.services and provider.models:
            assert provider.recommended_model("chat"), f"{provider.id} needs a chat model"


def test_configured_follows_the_environment(
    catalog: ProviderCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    groq = catalog.get("groq")
    assert not groq.configured
    monkeypatch.setenv("GROQ_API_KEY", "   ")
    assert not groq.configured  # whitespace does not count
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    assert groq.configured
    assert catalog.get("ollama").configured  # no key needed


def test_guess_model_type() -> None:
    assert guess_model_type("gemini-embedding-001") == "embedding"
    assert guess_model_type("jina-reranker-v2") == "rerank"
    assert guess_model_type("whisper-large-v3") == "other"
    assert guess_model_type("llama-3.3-70b") == "chat"


def test_merge_marks_curated_availability_and_appends_live_models() -> None:
    curated = [CatalogModel(id="a", recommended=True), CatalogModel(id="gone")]
    merged = merge_models(curated, [DiscoveredModel(id="a"), DiscoveredModel(id="new")])
    by_id = {m.id: m for m in merged}
    assert by_id["a"].available is True and by_id["a"].curated
    assert by_id["gone"].available is False
    assert by_id["new"].available is True and not by_id["new"].curated
    assert all(m.available is None for m in merge_models(curated, None))


async def _service(
    settings: Settings, db: Database, catalog: ProviderCatalog
) -> tuple[ProviderService, httpx.AsyncClient]:
    http = httpx.AsyncClient(transport=_mock_transport())
    usage = UsageStore(db)
    return ProviderService(
        settings, catalog, http, usage, ProviderRateLimiter(catalog, usage)
    ), http


async def test_status_uses_discovery_for_local_and_keyed_providers(
    settings: Settings, db: Database, catalog: ProviderCatalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    service, http = await _service(settings, db, catalog)
    try:
        ollama = await service.status("ollama")
        assert ollama.state == "ready" and ollama.reachable
        types = {m.id: m.type for m in ollama.models}
        assert types["gemma4:e4b"] == "chat" and types["nomic-embed-text:latest"] == "embedding"

        openrouter = await service.status("openrouter")
        ids = [m.id for m in openrouter.models if m.available]
        assert "google/gemma-4-31b-it:free" in ids and "paid/model" not in ids

        groq = await service.status("groq")
        assert groq.state == "not_configured" and groq.env_key == "GROQ_API_KEY"
    finally:
        await http.aclose()


async def test_privacy_mode_blocks_cloud_providers(
    settings: Settings, db: Database, catalog: ProviderCatalog
) -> None:
    settings.privacy_mode = True
    service, http = await _service(settings, db, catalog)
    try:
        statuses = {s.id: s for s in await service.statuses()}
        assert statuses["gemini"].state == "blocked_by_privacy"
        assert statuses["ollama"].state == "ready"
        result = await service.test("gemini", ProviderTestRequest())
        assert not result.ok and "Privacy" in (result.error or "")
    finally:
        await http.aclose()


async def test_embedding_only_providers_are_not_chat_tested(
    settings: Settings, db: Database, catalog: ProviderCatalog
) -> None:
    service, http = await _service(settings, db, catalog)
    try:
        result = await service.test("voyage", ProviderTestRequest())
        assert not result.ok and "embeddings" in (result.error or "")
    finally:
        await http.aclose()
