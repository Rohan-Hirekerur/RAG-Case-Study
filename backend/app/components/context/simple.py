"""Simple context packing: numbered sources in rank order until the token budget is full."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import ContextBuilder, ContextItem, ContextResult
from app.core.documents import RetrievedChunk, approx_tokens
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


class SimpleContextParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_budget: int = Field(
        2000, ge=200, le=32000, description="Maximum (approximate) tokens of retrieved text"
    )
    source_template: str = Field(
        "[{n}] (page {pages})\n{text}",
        description="How each source is written. Placeholders: {n}, {pages}, {text}",
        json_schema_extra={"x-widget": "textarea"},
    )
    separator: str = Field("\n\n", description="Text placed between sources")


def format_pages(pages: Sequence[int]) -> str:
    if not pages:
        return "?"
    if len(pages) == 1:
        return str(pages[0])
    return f"{pages[0]}-{pages[-1]}"


@register_component
class SimpleContextBuilder(ContextBuilder):
    meta = ComponentMeta(
        id="context_builder.simple",
        stage=Stage.CONTEXT_BUILDER,
        name="Simple numbered packing",
        summary=(
            "Writes the retrieved chunks as numbered sources, best first, and stops when the "
            "token budget is used up."
        ),
        pros=["Transparent and predictable", "Numbers give the model something to cite"],
        cons=[
            "No de-duplication: overlapping chunks waste budget",
            "Keeps rank order, so key facts can land in the middle where models attend least",
            "Token counts are approximate (four characters per token)",
        ],
        best_for=["Baselines", "Small top-k"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT",
        phase=1,
        tags=["baseline"],
    )
    Params = SimpleContextParams

    def build(self, question: str, hits: Sequence[RetrievedChunk]) -> ContextResult:
        params = SimpleContextParams.model_validate(self.params.model_dump())
        sep_tokens = approx_tokens(params.separator)
        items: list[ContextItem] = []
        blocks: list[str] = []
        dropped: list[str] = []
        used = 0
        for hit in hits:
            block = params.source_template.format(
                n=len(items) + 1, pages=format_pages(hit.pages), text=hit.text.strip()
            )
            tokens = approx_tokens(block)
            extra = tokens + (sep_tokens if blocks else 0)
            if used + extra > params.token_budget:
                dropped.append(hit.chunk_id)
                continue
            used += extra
            blocks.append(block)
            items.append(
                ContextItem(
                    number=len(items) + 1,
                    chunk_id=hit.chunk_id,
                    pages=list(hit.pages),
                    tokens=tokens,
                    text=hit.text,
                )
            )
        return ContextResult(
            text=params.separator.join(blocks),
            items=items,
            dropped=dropped,
            tokens=used,
            budget=params.token_budget,
        )
