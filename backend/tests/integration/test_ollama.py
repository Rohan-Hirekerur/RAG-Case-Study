"""Talks to the real Ollama on the host. Run inside the container: pytest -m integration"""

import httpx
import pytest

from app.llm.catalog import ProviderCatalog
from app.llm.rate_limit import ProviderRateLimiter
from app.llm.service import ProviderService, ProviderTestRequest
from app.llm.usage import UsageStore
from app.settings import Settings, get_settings
from app.storage.db import Database

pytestmark = pytest.mark.integration


async def test_ollama_discovery_and_a_tiny_completion(
    settings: Settings, db: Database, catalog: ProviderCatalog
) -> None:
    settings.ollama_base_url = get_settings().ollama_base_url  # the real host Ollama
    settings.provider_timeout_s = 300
    settings.discovery_timeout_s = 15
    async with httpx.AsyncClient() as http:
        usage = UsageStore(db)
        service = ProviderService(
            settings, catalog, http, usage, ProviderRateLimiter(catalog, usage)
        )
        status = await service.status("ollama")
        assert status.state == "ready", status.message
        chat_models = [m.id for m in status.models if m.available and m.type == "chat"]
        assert chat_models, "no chat model installed in Ollama"

        model = "gemma4:e4b" if "gemma4:e4b" in chat_models else chat_models[0]
        result = await service.test("ollama", ProviderTestRequest(model=model))
        assert result.ok, result.error
        assert result.latency_ms and result.latency_ms > 0
        assert (await usage.today("ollama")).requests == 1
