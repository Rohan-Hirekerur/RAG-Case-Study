"""Fixed-size windows: cut every N characters or N tokens, with optional overlap."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.components.base import Chunker
from app.components.chunkers.common import make_chunk, trim_span
from app.core.documents import Chunk, ParsedDocument
from app.core.tokenizers import DEFAULT_TOKENIZER, TOKENIZER_LABELS, TokenizerId, get_counter
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


class FixedParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit: Literal["characters", "tokens"] = Field(
        "characters",
        description="Measure the window in characters, or in the chosen tokenizer's tokens",
        json_schema_extra={"x-enum-labels": {"characters": "Characters", "tokens": "Tokens"}},
    )
    size: int = Field(500, ge=20, le=8000, description="Window length, in the chosen unit")
    overlap: int = Field(0, ge=0, le=2000, description="Units repeated between windows")
    tokenizer: TokenizerId = Field(
        DEFAULT_TOKENIZER,
        description="Tokenizer used when the unit is tokens",
        json_schema_extra={"x-enum-labels": TOKENIZER_LABELS},
    )

    @model_validator(mode="after")
    def _overlap_smaller_than_size(self) -> Self:
        if self.overlap >= self.size:
            raise ValueError("overlap must be smaller than size")
        return self


@register_component
class FixedChunker(Chunker):
    meta = ComponentMeta(
        id="chunker.fixed",
        stage=Stage.CHUNKER,
        name="Fixed-size windows",
        summary=(
            "Cuts the text every N characters or N tokens, ignoring words, sentences and "
            "tables. The simplest possible chunker, and the reference point for all others."
        ),
        pros=[
            "Trivial to implement and to reason about",
            "Token windows never exceed the embedder's limit",
            "Uniform sizes make cost and context budgets predictable",
        ],
        cons=[
            "Cuts words, sentences, table rows and numbers in half",
            "A fact split across two windows matches neither well",
            "Overlap only partly helps, and duplicates text in the index",
        ],
        best_for=["A baseline to compare against", "Uniform text such as logs or transcripts"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Own code (MIT)",
        phase=3,
        tags=["baseline"],
    )
    Params = FixedParams

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        params = FixedParams.model_validate(self.params.model_dump())
        text = document.canonical_text
        if params.unit == "tokens":
            spans = get_counter(params.tokenizer).split_points(text, params.size, params.overlap)
        else:
            step = params.size - params.overlap
            spans = [(s, min(s + params.size, len(text))) for s in range(0, len(text), step)]
            spans = [s for i, s in enumerate(spans) if i == 0 or spans[i - 1][1] < len(text)]
        chunks: list[Chunk] = []
        for raw_start, raw_end in spans:
            start, end = trim_span(text, raw_start, raw_end)
            if end > start:
                chunks.append(make_chunk(document, len(chunks), start, end))
        return chunks
