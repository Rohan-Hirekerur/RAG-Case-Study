"""Sentence groups: whole sentences packed together up to a size limit."""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.components.base import Chunker
from app.components.chunkers.common import make_chunk, pack, sentence_spans
from app.core.documents import Chunk, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


class SentenceParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_chars: int = Field(800, ge=100, le=6000, description="Largest chunk, in characters")
    max_sentences: int = Field(
        8, ge=1, le=50, description="Most sentences in one chunk, whatever their length"
    )
    overlap_sentences: int = Field(
        1, ge=0, le=10, description="Sentences repeated at the start of the next chunk"
    )

    @model_validator(mode="after")
    def _overlap_smaller_than_group(self) -> Self:
        if self.overlap_sentences >= self.max_sentences:
            raise ValueError("overlap_sentences must be smaller than max_sentences")
        return self


@register_component
class SentenceChunker(Chunker):
    meta = ComponentMeta(
        id="chunker.sentence",
        stage=Stage.CHUNKER,
        name="Sentence groups",
        summary=(
            "Splits the text into sentences, then packs whole sentences into chunks up to a "
            "size limit, optionally repeating the last sentence of each chunk in the next."
        ),
        pros=[
            "Never cuts a sentence, so each fact stays readable",
            "Overlap by whole sentences is cleaner than overlap by characters",
            "Rule-based splitter: no model, no download, instant",
        ],
        cons=[
            "Knows nothing about sections or tables; a heading can end up alone at a chunk end",
            "Rule-based splitting misses odd abbreviations and run-on PDF lines",
            "Treats each table row as a sentence, so rows can still be separated from the header",
        ],
        best_for=["Narrative prose", "FAQ-style and policy text"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Own code (MIT)",
        phase=3,
    )
    Params = SentenceParams

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        params = SentenceParams.model_validate(self.params.model_dump())
        units = sentence_spans(document.canonical_text)
        groups: list[list[int]] = []
        for group in pack(
            units, params.max_chars, lambda s: s[1] - s[0] + 1, params.overlap_sentences
        ):
            # Also cap the number of sentences, keeping the overlap between the pieces.
            step = params.max_sentences - params.overlap_sentences
            for first in range(0, len(group), step):
                groups.append(group[first : first + params.max_sentences])
                if first + params.max_sentences >= len(group):
                    break
        chunks: list[Chunk] = []
        for group in groups:
            start, end = units[group[0]][0], units[group[-1]][1]
            chunks.append(
                make_chunk(document, len(chunks), start, end, meta={"sentences": len(group)})
            )
        return chunks
