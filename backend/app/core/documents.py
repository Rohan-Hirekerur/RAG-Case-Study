"""The data that flows between pipeline stages.

Every parser produces a ``ParsedDocument``; every chunker produces ``Chunk`` objects whose
character spans point back into ``ParsedDocument.canonical_text``. That chain (chunk → span →
elements → page) lets the UI show exactly where a chunk, retrieval hit or citation came from.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from app.core.tables import TableData


class ElementType(StrEnum):
    TITLE = "title"
    SECTION_HEADER = "section_header"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE = "table"
    FIGURE = "figure"
    CAPTION = "caption"
    FOOTNOTE = "footnote"
    HEADER = "header"
    FOOTER = "footer"
    FORMULA = "formula"


class ElementSource(StrEnum):
    TEXT_LAYER = "text_layer"
    OCR = "ocr"
    VLM = "vlm"


class BBox(BaseModel):
    """A box on a page in PDF points, origin top-left."""

    x0: float
    y0: float
    x1: float
    y1: float


class Element(BaseModel):
    type: ElementType
    text: str
    page: int = Field(ge=1)
    start: int = Field(ge=0, description="Start offset in canonical_text")
    end: int = Field(ge=0, description="End offset in canonical_text (exclusive)")
    bbox: BBox | None = None
    section_path: list[str] = Field(default_factory=list)
    source: ElementSource = ElementSource.TEXT_LAYER
    level: int | None = Field(None, description="Heading level (1 = top) for titles and headers")
    table: TableData | None = Field(None, description="The recovered grid, for table elements")
    confidence: float | None = Field(None, description="OCR or model confidence, 0 to 1")


class Page(BaseModel):
    number: int = Field(ge=1)
    width: float | None = None
    height: float | None = None
    start: int = Field(ge=0, description="Start offset of this page in canonical_text")
    end: int = Field(ge=0)
    char_count: int = 0
    has_text_layer: bool = True


class ParsedDocument(BaseModel):
    parser_id: str
    filename: str
    pages: list[Page]
    elements: list[Element]
    canonical_text: str = Field(description="Exactly the text that later stages see")
    warnings: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)

    def pages_for_span(self, start: int, end: int) -> list[int]:
        """Page numbers that overlap the half-open character span [start, end)."""
        return [p.number for p in self.pages if p.start < max(end, start + 1) and p.end > start]


class Chunk(BaseModel):
    id: str
    index: int = Field(ge=0)
    text: str = Field(description="What the LLM sees")
    embed_text: str = Field(description="What gets vectorized (may add headers or questions)")
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    pages: list[int] = Field(default_factory=list)
    section_path: list[str] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)

    @property
    def char_count(self) -> int:
        return len(self.text)


class RetrievedChunk(BaseModel):
    """A chunk returned by a retriever, with its rank (1-based) and score."""

    chunk_id: str
    rank: int = Field(ge=1)
    score: float
    text: str
    pages: list[int] = Field(default_factory=list)
    chunk_index: int | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


def approx_tokens(text: str) -> int:
    """Rough token count (about four characters per token for English).

    Good enough for budgets and charts in Phase 1; Phase 6 swaps in each model's tokenizer.
    """
    return max(1, round(len(text) / 4)) if text else 0
