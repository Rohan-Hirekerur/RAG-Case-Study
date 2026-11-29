"""Structure-aware chunking over the parser's typed elements (headings, paragraphs, tables).

Two modes, named after Docling's chunkers because they follow the same ideas, but working on
our ``Element`` list so they apply after *any* parser:

- **hierarchical**: one chunk per content element (paragraph, list item, table), with the
  headings above it attached to the front. Nothing is ever merged or cut.
- **hybrid**: starts from hierarchical, then (1) splits elements that are over the token limit
  (prose at sentence boundaries; tables between rows, repeating the header row on every piece)
  and (2) merges small neighbours that share a section, up to the limit.

The chunk ``text`` joins the element texts (page headers and footers are skipped); its span
runs from the first element to the last. A chunker can only respect the structure the parser
recovered: after pypdf, which finds no tables or headings, this behaves like paragraph packing.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Chunker
from app.components.chunkers.common import (
    HEADINGS,
    content_elements,
    make_chunk,
    pack,
    sentence_spans,
)
from app.core.documents import Chunk, Element, ElementType, ParsedDocument
from app.core.tokenizers import DEFAULT_TOKENIZER, TOKENIZER_LABELS, TokenizerId, length_function
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

_SEPARATOR_ROW = re.compile(r"^\s*\|?\s*:?-{3,}")


class StructureParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["hybrid", "hierarchical"] = Field(
        "hybrid",
        description="Hierarchical: one chunk per element. Hybrid: also split and merge by tokens",
        json_schema_extra={
            "x-enum-labels": {
                "hybrid": "Hybrid (split and merge by tokens)",
                "hierarchical": "Hierarchical (one element per chunk)",
            }
        },
    )
    max_tokens: int = Field(
        400, ge=32, le=8000, description="Hybrid mode: largest chunk, in the tokenizer's tokens"
    )
    tokenizer: TokenizerId = Field(
        DEFAULT_TOKENIZER,
        description="Count tokens as this embedding model does",
        json_schema_extra={"x-enum-labels": TOKENIZER_LABELS},
    )
    merge_peers: bool = Field(
        True, description="Hybrid mode: merge small neighbours from the same section"
    )
    oversize_tables: Literal["split_rows", "keep_whole"] = Field(
        "split_rows",
        description="Hybrid mode: what to do with a table over the limit",
        json_schema_extra={
            "x-enum-labels": {
                "split_rows": "Split between rows, repeating the header",
                "keep_whole": "Keep whole (may be truncated by the embedder)",
            }
        },
    )
    skip_furniture: bool = Field(True, description="Leave out running page headers and footers")


@dataclass
class _Segment:
    element: int  # index into the content element list
    start: int
    end: int
    text: str


@dataclass
class _Piece:
    segments: list[_Segment] = field(default_factory=list)
    section: tuple[str, ...] = ()
    meta: dict[str, Any] = field(default_factory=dict)
    leads_with_heading: bool = False

    def text(self, canonical: str) -> str:
        parts: list[str] = []
        for i, seg in enumerate(self.segments):
            if i:
                prev = self.segments[i - 1]
                same = prev.element == seg.element and prev.end <= seg.start
                parts.append(canonical[prev.end : seg.start] if same else "\n\n")
            parts.append(seg.text)
        return "".join(parts)


@register_component
class StructureChunker(Chunker):
    meta = ComponentMeta(
        id="chunker.structure",
        stage=Stage.CHUNKER,
        name="Structure-aware (hierarchical / hybrid)",
        summary=(
            "Chunks along the document's own structure: headings start a chunk and stay with "
            "their text, tables are kept whole or split between rows with the header repeated, "
            "and small neighbours in a section are merged up to a token limit."
        ),
        pros=[
            "Never cuts a table row; split tables repeat their header row",
            "Headings stay attached to the text they introduce",
            "Sized in the embedder's own tokens, so nothing is silently truncated",
        ],
        cons=[
            "Only as good as the parser: pypdf finds no headings or tables to respect",
            "Chunk sizes vary a lot (a one-line paragraph can be its own chunk)",
            "Hierarchical mode can produce many tiny chunks",
        ],
        best_for=["Reports, manuals and policies with headings and tables", "Structured parsers"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Own code (MIT); modes follow Docling's chunkers",
        phase=3,
        tags=["recommended"],
    )
    Params = StructureParams

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        params = StructureParams.model_validate(self.params.model_dump())
        elements = content_elements(document, params.skip_furniture)
        length = length_function("tokens", params.tokenizer)
        pieces = _hierarchical(elements)
        if params.mode == "hybrid":
            pieces = _split_oversize(pieces, elements, document, length, params)
            if params.merge_peers:
                pieces = _merge_peers(pieces, document.canonical_text, length, params.max_tokens)
        chunks: list[Chunk] = []
        for piece in pieces:
            start = min(s.start for s in piece.segments)
            end = max(s.end for s in piece.segments)
            types = sorted({elements[s.element].type.value for s in piece.segments})
            chunks.append(
                make_chunk(
                    document,
                    len(chunks),
                    start,
                    end,
                    text=piece.text(document.canonical_text),
                    section_path=list(piece.section),
                    meta={"element_types": types, **piece.meta},
                )
            )
        return chunks


def _whole(index: int, element: Element) -> _Segment:
    return _Segment(index, element.start, element.end, element.text)


def _hierarchical(elements: list[Element]) -> list[_Piece]:
    """One piece per content element, with any headings above it attached to the front."""
    pieces: list[_Piece] = []
    pending: list[_Segment] = []
    for i, element in enumerate(elements):
        if element.type in HEADINGS:
            pending.append(_whole(i, element))
            continue
        pieces.append(
            _Piece(
                segments=[*pending, _whole(i, element)],
                section=tuple(element.section_path),
                leads_with_heading=bool(pending),
            )
        )
        pending = []
    if pending:  # headings at the very end with nothing after them
        section = tuple(elements[pending[-1].element].section_path)
        pieces.append(_Piece(segments=pending, section=section, leads_with_heading=True))
    return pieces


def _split_oversize(
    pieces: list[_Piece],
    elements: list[Element],
    doc: ParsedDocument,
    length: Callable[[str], int],
    params: StructureParams,
) -> list[_Piece]:
    result: list[_Piece] = []
    for piece in pieces:
        if length(piece.text(doc.canonical_text)) <= params.max_tokens:
            result.append(piece)
            continue
        headings = [s for s in piece.segments if elements[s.element].type in HEADINGS]
        body = piece.segments[-1]
        element = elements[body.element]
        budget = max(16, params.max_tokens - sum(length(h.text) for h in headings))
        if element.type is ElementType.TABLE:
            if params.oversize_tables == "keep_whole":
                result.append(piece)
                continue
            parts = _split_table(body, element, budget, length)
        else:
            parts = _split_prose(body, doc, budget, length)
        for n, part in enumerate(parts):
            meta = {**part.meta, "part": f"{n + 1}/{len(parts)}"}
            segments = [*headings, *part.segments] if n == 0 else part.segments
            result.append(
                _Piece(
                    segments=segments,
                    section=piece.section,
                    meta=meta,
                    leads_with_heading=piece.leads_with_heading and n == 0,
                )
            )
    return result


def _split_prose(
    body: _Segment, doc: ParsedDocument, budget: int, length: Callable[[str], int]
) -> list[_Piece]:
    text = doc.canonical_text
    units = sentence_spans(text, body.start, body.end)
    groups = pack(units, budget, lambda s: length(text[s[0] : s[1]]) + 1)
    pieces = []
    for group in groups:
        start, end = units[group[0]][0], units[group[-1]][1]
        pieces.append(_Piece(segments=[_Segment(body.element, start, end, text[start:end])]))
    return pieces


def _split_table(
    body: _Segment, element: Element, budget: int, length: Callable[[str], int]
) -> list[_Piece]:
    """Split a table between rows; every piece starts with the header row(s)."""
    lines, offsets, cursor = [], [], body.start
    for line in element.text.split("\n"):
        lines.append(line)
        offsets.append((cursor, cursor + len(line)))
        cursor += len(line) + 1
    if len(lines) > 1 and _SEPARATOR_ROW.match(lines[1]):
        header_count = 2  # Markdown: the header row and the |---| line
    else:
        header_count = element.table.header_rows if element.table else 1
    header_count = min(header_count, len(lines) - 1) if len(lines) > 1 else 0
    header = "\n".join(lines[:header_count])
    rows = list(range(header_count, len(lines)))
    row_budget = max(8, budget - length(header))
    sizes = [length(lines[r]) + 1 for r in rows]
    groups: list[list[int]] = []
    current: list[int] = []
    total = 0
    for position, size in enumerate(sizes):
        if current and total + size > row_budget:
            groups.append(current)
            current, total = [], 0
        current.append(position)
        total += size
    if current:
        groups.append(current)
    pieces: list[_Piece] = []
    for group in groups:
        first, last = rows[group[0]], rows[group[-1]]
        body_text = "\n".join(lines[first : last + 1])
        start = offsets[0][0] if not pieces else offsets[first][0]
        pieces.append(
            _Piece(
                segments=[
                    _Segment(
                        body.element,
                        start,
                        offsets[last][1],
                        f"{header}\n{body_text}" if header else body_text,
                    )
                ],
                meta={"table_rows": len(group), "header_repeated": bool(header and pieces)},
            )
        )
    return pieces


def _merge_peers(
    pieces: list[_Piece], canonical: str, length: Callable[[str], int], max_tokens: int
) -> list[_Piece]:
    """Merge neighbours from the same section while they fit; a heading always starts afresh."""
    merged: list[_Piece] = []
    for piece in pieces:
        if merged:
            last = merged[-1]
            combined = _Piece(segments=[*last.segments, *piece.segments], section=last.section)
            if (
                last.section == piece.section
                and not piece.leads_with_heading
                and "part" not in last.meta
                and "part" not in piece.meta
                and length(combined.text(canonical)) <= max_tokens
            ):
                combined.leads_with_heading = last.leads_with_heading
                merged[-1] = combined
                continue
        merged.append(piece)
    return merged
