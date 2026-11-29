"""Answer generation with a chat model chosen from the provider catalogue."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import ContextResult, GenerationResult, TokenCallback
from app.llm.gateway import LLMGateway
from app.registry import (
    Component,
    ComponentMeta,
    CostClass,
    Egress,
    LatencyClass,
    Stage,
    register_component,
)

DEFAULT_SYSTEM_PROMPT = (
    "You answer questions about a document using only the numbered sources provided. "
    "If the sources do not contain the answer, say that you don't know. Be concise.\n\n"
    "{citation_instructions}"
)
DEFAULT_USER_TEMPLATE = "Sources:\n\n{context}\n\nQuestion: {question}"


class LLMGeneratorParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(
        "auto",
        description=(
            "Provider id from the Providers page, or 'auto' for the first configured free "
            "cloud tier, falling back to local Ollama"
        ),
    )
    model: str = Field("", description="Model id; leave empty for the provider's default")
    temperature: float = Field(0.0, ge=0.0, le=2.0, description="0 is deterministic and cached")
    max_tokens: int = Field(
        1024,
        ge=32,
        le=8192,
        description="Maximum output tokens, including any hidden reasoning tokens",
    )
    reasoning: Literal["off", "on", "model_default"] = Field(
        "off",
        description=(
            "Thinking models (gemma4, qwen3, gpt-oss…) can reason before answering. It is slower "
            "and its tokens count against max_tokens; 'on' shows the reasoning in the Inspector"
        ),
        json_schema_extra={
            "x-enum-labels": {
                "off": "Off (answer directly)",
                "on": "On (show reasoning)",
                "model_default": "Model default (may reason silently)",
            }
        },
    )
    system_prompt: str = Field(
        DEFAULT_SYSTEM_PROMPT,
        description="Instructions for the model. {citation_instructions} is filled in.",
        json_schema_extra={"x-widget": "textarea"},
    )
    user_template: str = Field(
        DEFAULT_USER_TEMPLATE,
        description="The user message. Placeholders: {context}, {question}",
        json_schema_extra={"x-widget": "textarea"},
    )


@register_component
class LLMGenerator(Component):
    meta = ComponentMeta(
        id="generator.llm",
        stage=Stage.GENERATOR,
        name="Chat model",
        summary=(
            "Sends the question and the packed sources to a chat model and streams its answer. "
            "Works with local Ollama or any configured free cloud tier."
        ),
        pros=[
            "Swap providers and models without changing the pipeline",
            "Temperature-0 answers are cached, saving free-tier quota",
        ],
        cons=[
            "Cloud providers receive the question and the retrieved document text",
            "Local CPU models are private but slow (several seconds to minutes)",
            "May still answer from its own knowledge instead of the sources",
        ],
        best_for=["Every pipeline: this is the G in RAG"],
        latency=LatencyClass.MODERATE,
        cost=CostClass.FREE_TIER,
        egress=Egress.PROVIDER_DEPENDENT,
        license="Depends on the model",
        phase=1,
        tags=["baseline"],
    )
    Params = LLMGeneratorParams

    @property
    def p(self) -> LLMGeneratorParams:
        return LLMGeneratorParams.model_validate(self.params.model_dump())

    def build_messages(
        self, question: str, context: ContextResult, citation_instructions: str
    ) -> list[dict[str, str]]:
        params = self.p
        system = params.system_prompt.replace("{citation_instructions}", citation_instructions)
        user = params.user_template.replace("{context}", context.text).replace(
            "{question}", question
        )
        return [{"role": "system", "content": system.strip()}, {"role": "human", "content": user}]

    async def generate(
        self,
        question: str,
        context: ContextResult,
        citation_instructions: str,
        gateway: LLMGateway,
        on_token: TokenCallback | None = None,
        on_reasoning: TokenCallback | None = None,
    ) -> GenerationResult:
        params = self.p
        resolved = gateway.resolve(params.provider, params.model)
        messages = self.build_messages(question, context, citation_instructions)
        outcome = await gateway.stream(
            resolved,
            messages,
            temperature=params.temperature,
            max_tokens=params.max_tokens,
            reasoning={"off": False, "on": True, "model_default": None}[params.reasoning],
            on_token=on_token,
            on_reasoning=on_reasoning,
        )
        return GenerationResult(
            text=outcome.text,
            provider=outcome.provider,
            model=outcome.model,
            latency_ms=outcome.latency_ms,
            ttft_ms=outcome.ttft_ms,
            input_tokens=outcome.input_tokens,
            output_tokens=outcome.output_tokens,
            cached=outcome.cached,
            messages=messages,
            reasoning=outcome.reasoning,
            finish_reason=outcome.finish_reason,
            hit_token_limit=outcome.hit_token_limit,
        )
