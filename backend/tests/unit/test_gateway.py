"""LLM gateway and generator component, using LangChain's fake chat model (no network)."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from app.components.base import ContextItem, ContextResult
from app.components.generators.llm import LLMGenerator
from app.llm.cache import ResponseCache, SqliteCache
from app.llm.catalog import ProviderCatalog, ProviderConfig
from app.llm.gateway import GenerationError, LLMGateway
from app.llm.rate_limit import ProviderRateLimiter
from app.llm.usage import UsageStore
from app.settings import Settings
from app.storage.db import Database


class FakeFactory:
    def __init__(self, reply: str = "Revenue was 5 [1].", fail: bool = False) -> None:
        self.reply = reply
        self.fail = fail
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def __call__(self, provider: ProviderConfig, model_id: str, **kwargs: Any) -> BaseChatModel:
        self.calls.append((provider.id, model_id, kwargs))
        if self.fail:
            raise_on_stream = RuntimeError("HTTP 429 rate limit")

            class Failing(GenericFakeChatModel):
                async def _astream(self, *a: Any, **k: Any):  # type: ignore[no-untyped-def,override]
                    raise raise_on_stream
                    yield  # pragma: no cover

            return Failing(messages=iter([]))
        return GenericFakeChatModel(messages=iter([AIMessage(content=self.reply)]))


@pytest.fixture
async def gateway_parts(
    settings: Settings, db: Database, catalog: ProviderCatalog, tmp_path: Any
) -> Any:
    sqlite = SqliteCache(tmp_path / "c.sqlite")
    await sqlite.open()
    usage = UsageStore(db)
    yield settings, catalog, usage, ResponseCache(sqlite)
    await sqlite.close()


def _gateway(parts: Any, factory: FakeFactory, **settings_overrides: Any) -> LLMGateway:
    settings, catalog, usage, cache = parts
    if settings_overrides:
        settings = settings.model_copy(update=settings_overrides)
    return LLMGateway(settings, catalog, ProviderRateLimiter(catalog, usage), usage, cache, factory)


def test_auto_prefers_cloud_then_falls_back_to_ollama(
    gateway_parts: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    gateway = _gateway(gateway_parts, FakeFactory())
    assert gateway.resolve("auto").provider == "ollama"  # conftest removes every key
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    resolved = gateway.resolve("auto")
    assert resolved.provider == "groq" and resolved.model
    assert gateway.resolve("ollama", "gemma4:12b-it-qat").model == "gemma4:12b-it-qat"


def test_privacy_mode_and_missing_keys_block(
    gateway_parts: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    private = _gateway(gateway_parts, FakeFactory(), privacy_mode=True)
    assert private.resolve("auto").provider == "ollama"
    with pytest.raises(GenerationError, match="Privacy mode"):
        private.resolve("groq")
    with pytest.raises(GenerationError, match="GOOGLE_API_KEY"):
        _gateway(gateway_parts, FakeFactory()).resolve("gemini")


async def test_stream_emits_tokens_records_usage_and_caches(gateway_parts: Any) -> None:
    factory = FakeFactory("Revenue was 5 [1].")
    gateway = _gateway(gateway_parts, factory)
    resolved = gateway.resolve("ollama")
    tokens: list[str] = []

    async def sink(text: str) -> None:
        tokens.append(text)

    messages = [{"role": "human", "content": "q"}]
    first = await gateway.stream(resolved, messages, on_token=sink)
    assert first.text == "Revenue was 5 [1]." and "".join(tokens) == first.text
    assert not first.cached and len(tokens) > 1
    assert factory.calls[0][2]["timeout"] == gateway.settings.local_llm_timeout_s
    usage = await gateway_parts[2].today("ollama")
    assert usage.requests == 1

    tokens.clear()
    second = await gateway.stream(resolved, messages, on_token=sink)
    assert second.cached and second.text == first.text and "".join(tokens) == first.text
    assert len(factory.calls) == 1  # served from the response cache

    await gateway.stream(resolved, messages, temperature=0.7)
    assert len(factory.calls) == 2  # non-zero temperature is never cached


async def test_stream_failure_is_wrapped_and_counted(gateway_parts: Any) -> None:
    gateway = _gateway(gateway_parts, FakeFactory(fail=True))
    with pytest.raises(GenerationError, match="failed"):
        await gateway.stream(gateway.resolve("ollama"), [{"role": "human", "content": "q"}])
    usage = await gateway_parts[2].today("ollama")
    assert usage.rate_limited == 1


async def test_generator_builds_prompt_and_returns_metadata(
    gateway_parts: Any, settings: Settings
) -> None:
    gateway = _gateway(gateway_parts, FakeFactory("It is 5 [1]."))
    context = ContextResult(
        text="[1] (page 2)\nRevenue: 5",
        items=[ContextItem(number=1, chunk_id="c1", pages=[2], tokens=5, text="Revenue: 5")],
        tokens=5,
        budget=100,
    )
    generator = LLMGenerator(LLMGenerator.parse_params({"provider": "ollama"}), settings)
    result = await generator.generate("What is revenue?", context, "Cite like [1].", gateway)

    assert result.text == "It is 5 [1]." and result.provider == "ollama"
    assert result.messages[0]["role"] == "system"
    assert "Cite like [1]." in result.messages[0]["content"]
    assert "[1] (page 2)" in result.messages[1]["content"]
    assert result.messages[1]["content"].endswith("Question: What is revenue?")


class ThinkingModel(GenericFakeChatModel):
    """Streams reasoning, then optional answer text, ending with Ollama's done_reason."""

    thoughts: str = "Let me think about the sources."
    answer: str = ""
    done_reason: str = "length"

    async def _astream(self, *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def,override]
        from langchain_core.messages import AIMessageChunk
        from langchain_core.outputs import ChatGenerationChunk

        for word in self.thoughts.split(" "):
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="", additional_kwargs={"reasoning_content": word + " "}
                )
            )
        for word in self.answer.split(" ") if self.answer else []:
            yield ChatGenerationChunk(message=AIMessageChunk(content=word + " "))
        yield ChatGenerationChunk(
            message=AIMessageChunk(
                content="",
                response_metadata={"done_reason": self.done_reason},
                usage_metadata={"input_tokens": 10, "output_tokens": 700, "total_tokens": 710},
            )
        )


class ThinkingFactory(FakeFactory):
    def __init__(self, answer: str = "", done_reason: str = "length") -> None:
        super().__init__()
        self.answer_text = answer
        self.done = done_reason

    def __call__(self, provider: ProviderConfig, model_id: str, **kwargs: Any) -> BaseChatModel:
        self.calls.append((provider.id, model_id, kwargs))
        return ThinkingModel(messages=iter([]), answer=self.answer_text, done_reason=self.done)


async def test_reasoning_that_uses_the_whole_budget_is_reported(gateway_parts: Any) -> None:
    factory = ThinkingFactory(answer="")
    gateway = _gateway(gateway_parts, factory)
    thoughts: list[str] = []

    async def on_reasoning(text: str) -> None:
        thoughts.append(text)

    outcome = await gateway.stream(
        gateway.resolve("ollama"),
        [{"role": "human", "content": "q"}],
        max_tokens=700,
        reasoning=True,
        on_reasoning=on_reasoning,
    )
    assert outcome.text == "" and outcome.ttft_ms is None
    assert outcome.reasoning.startswith("Let me think") and "".join(thoughts) == outcome.reasoning
    assert outcome.hit_token_limit and outcome.output_tokens == 700
    assert factory.calls[0][2]["reasoning"] is True
    # Empty answers are never cached, so the next attempt calls the model again.
    await gateway.stream(
        gateway.resolve("ollama"), [{"role": "human", "content": "q"}], reasoning=True
    )
    assert len(factory.calls) == 2


async def test_generator_turns_reasoning_off_by_default(
    gateway_parts: Any, settings: Settings
) -> None:
    factory = ThinkingFactory(answer="It is 5 [1].", done_reason="stop")
    gateway = _gateway(gateway_parts, factory)
    context = ContextResult(text="[1] x", items=[], tokens=1, budget=10)
    generator = LLMGenerator(LLMGenerator.parse_params({"provider": "ollama"}), settings)
    result = await generator.generate("q", context, "", gateway)
    assert factory.calls[-1][2]["reasoning"] is False
    assert result.text.strip() == "It is 5 [1]." and not result.hit_token_limit

    shown = LLMGenerator(
        LLMGenerator.parse_params({"provider": "ollama", "reasoning": "on"}), settings
    )
    assert (await shown.generate("q2", context, "", gateway)).reasoning
    default = LLMGenerator(
        LLMGenerator.parse_params({"provider": "ollama", "reasoning": "model_default"}), settings
    )
    await default.generate("q3", context, "", gateway)
    assert factory.calls[-1][2]["reasoning"] is None


def test_factory_passes_reasoning_to_ollama(catalog: ProviderCatalog) -> None:
    from app.llm.factory import create_chat_model

    ollama = catalog.get("ollama")
    off = create_chat_model(ollama, "gemma4:e4b", ollama_base_url="http://x", reasoning=False)
    default = create_chat_model(ollama, "gemma4:e4b", ollama_base_url="http://x")
    assert getattr(off, "reasoning", "missing") is False
    assert getattr(default, "reasoning", "missing") is None
