"""Recursive character splitting: try paragraph breaks first, then lines, words, characters."""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.components.base import Chunker
from app.core.documents import Chunk, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

DEFAULT_SEPARATORS = ["\n\n", "\n", " ", ""]


class RecursiveParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_size: int = Field(
        800, ge=100, le=4000, description="Target maximum chunk length in characters"
    )
    chunk_overlap: int = Field(
        100, ge=0, le=1000, description="Characters repeated between neighbouring chunks"
    )
    keep_separator: bool = Field(
        True, description="Keep the break characters at the start of the next chunk"
    )

    @model_validator(mode="after")
    def _overlap_smaller_than_size(self) -> Self:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self


@register_component
class RecursiveChunker(Chunker):
    meta = ComponentMeta(
        id="chunker.recursive",
        stage=Stage.CHUNKER,
        name="Recursive character splitter",
        summary=(
            "Splits on the largest natural break that keeps chunks under the size limit: "
            "blank lines, then line breaks, then spaces, then characters."
        ),
        pros=[
            "The most common default; fast and predictable",
            "Respects paragraphs when the parser keeps them",
            "Overlap reduces the chance of cutting a fact in half",
        ],
        cons=[
            "Knows nothing about headings, tables or meaning",
            "Can separate a table's header row from its values",
            "Size is in characters, not the embedding model's tokens",
        ],
        best_for=["A baseline for prose", "Documents without reliable structure"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT",
        phase=1,
        tags=["baseline"],
        requires={"python_packages": ["langchain_text_splitters"]},
    )
    Params = RecursiveParams

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        params = RecursiveParams.model_validate(self.params.model_dump())
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=params.chunk_size,
            chunk_overlap=params.chunk_overlap,
            separators=DEFAULT_SEPARATORS,
            keep_separator=params.keep_separator,
            add_start_index=True,
            strip_whitespace=True,
        )
        chunks: list[Chunk] = []
        for doc in splitter.create_documents([document.canonical_text]):
            text = doc.page_content
            start = int(doc.metadata.get("start_index", -1))
            if start < 0:  # the splitter could not locate the text; search for it ourselves
                start = document.canonical_text.find(text)
            start = max(start, 0)
            end = start + len(text)
            chunks.append(
                Chunk(
                    id=f"chunk-{len(chunks):05d}",
                    index=len(chunks),
                    text=text,
                    embed_text=text,
                    start=start,
                    end=end,
                    pages=document.pages_for_span(start, end),
                )
            )
        return chunks
