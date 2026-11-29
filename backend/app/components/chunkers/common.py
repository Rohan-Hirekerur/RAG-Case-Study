"""Shared building blocks for chunkers: spans to chunks, sentence splitting and greedy packing.

Every helper works on character offsets into ``ParsedDocument.canonical_text`` so the chunks
they produce can always be traced back to elements, pages and boxes on the page.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from app.core.documents import Chunk, Element, ElementType, ParsedDocument

Span = tuple[int, int]

FURNITURE = {ElementType.HEADER, ElementType.FOOTER}
HEADINGS = {ElementType.TITLE, ElementType.SECTION_HEADER}

# Words that end in a full stop without ending the sentence.
_ABBREVIATIONS = {
    "e.g", "i.e", "etc", "vs", "mr", "mrs", "ms", "dr", "prof", "no", "nos", "fig", "figs",
    "approx", "inc", "ltd", "co", "corp", "st", "jan", "feb", "mar", "apr", "jun", "jul",
    "aug", "sep", "sept", "oct", "nov", "dec", "p", "pp", "vol", "cf", "al",
}  # fmt: skip
_BOUNDARY = re.compile(r"[.!?]+[\"')\]’”]*\s+")  # noqa: RUF001
_STARTS_SENTENCE = re.compile(r"[A-Z0-9\"'(\[“‘¹²³•\-–*$£€]")  # noqa: RUF001
_LIST_LINE = re.compile(r"^\s*(?:[-•*–]|\d+[.)])\s+")  # noqa: RUF001


def trim_span(text: str, start: int, end: int) -> Span:
    """Shrink a span so it neither starts nor ends with whitespace."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def section_path_for(doc: ParsedDocument, start: int, end: int) -> list[str]:
    """The section path of the first content element in the span, else of the one before it."""
    before: list[str] = []
    for element in doc.elements:
        if element.type in FURNITURE:
            continue
        if element.end <= start:
            before = element.section_path
            continue
        if element.start < max(end, start + 1):
            return list(element.section_path)
        break
    return list(before)


def make_chunk(
    doc: ParsedDocument,
    index: int,
    start: int,
    end: int,
    *,
    text: str | None = None,
    embed_text: str | None = None,
    meta: dict[str, Any] | None = None,
    section_path: list[str] | None = None,
) -> Chunk:
    """A chunk for the span [start, end); ``text`` defaults to exactly that span."""
    body = doc.canonical_text[start:end] if text is None else text
    return Chunk(
        id=f"chunk-{index:05d}",
        index=index,
        text=body,
        embed_text=body if embed_text is None else embed_text,
        start=start,
        end=end,
        pages=doc.pages_for_span(start, end),
        section_path=section_path_for(doc, start, end) if section_path is None else section_path,
        meta=dict(meta or {}),
    )


def renumber(chunks: Sequence[Chunk]) -> list[Chunk]:
    return [c.model_copy(update={"id": f"chunk-{i:05d}", "index": i}) for i, c in enumerate(chunks)]


def sentence_spans(text: str, start: int = 0, end: int | None = None) -> list[Span]:
    """Sentence-like units in ``text[start:end]``, as absolute spans.

    A rule-based splitter (no model, no download), good enough for business prose:

    - blank lines always separate units, so headings and paragraphs never merge;
    - table rows (lines starting with ``|``) and list items are one unit per line;
    - inside prose, a sentence ends at ``.``, ``!`` or ``?`` followed by space and a capital,
      digit or quote, unless the word before is a known abbreviation ("e.g.", "No.") or a
      single initial. Decimal points ("18.4%") are never followed by space, so they are safe.
    """
    stop = len(text) if end is None else end
    spans: list[Span] = []
    for block_start, block_end in _blocks(text, start, stop):
        block = text[block_start:block_end]
        lines = block.split("\n")
        if all(_is_row(line) for line in lines if line.strip()):
            spans.extend(_line_spans(text, block_start, block_end))
            continue
        cursor = block_start
        for match in _BOUNDARY.finditer(block):
            boundary = block_start + match.end()
            following = text[boundary : boundary + 1]
            if not following or not _STARTS_SENTENCE.match(following):
                continue
            word = re.search(r"(\S+?)[.!?]+[\"')\]’”]*$", block[: match.end()].rstrip())  # noqa: RUF001
            token = word.group(1).lower().lstrip("(\"'") if word else ""
            if token in _ABBREVIATIONS or (len(token) == 1 and token.isalpha()):
                continue
            spans.append(trim_span(text, cursor, block_start + match.start() + 1))
            cursor = boundary
        spans.append(trim_span(text, cursor, block_end))
    return [s for s in spans if s[1] > s[0]]


def _is_row(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") or bool(_LIST_LINE.match(line))


def _blocks(text: str, start: int, end: int) -> list[Span]:
    blocks: list[Span] = []
    cursor = start
    for match in re.finditer(r"\n\s*\n", text[start:end]):
        blocks.append(trim_span(text, cursor, start + match.start()))
        cursor = start + match.end()
    blocks.append(trim_span(text, cursor, end))
    return [b for b in blocks if b[1] > b[0]]


def _line_spans(text: str, start: int, end: int) -> list[Span]:
    spans, cursor = [], start
    for line in text[start:end].split("\n"):
        spans.append(trim_span(text, cursor, cursor + len(line)))
        cursor += len(line) + 1
    return [s for s in spans if s[1] > s[0]]


def pack(
    units: Sequence[Span],
    max_size: int,
    size_of: Callable[[Span], int],
    overlap_units: int = 0,
) -> list[list[int]]:
    """Group consecutive units greedily so each group stays within ``max_size``.

    Returns lists of unit indexes. A unit larger than ``max_size`` becomes a group of its own
    (the caller decides whether to split it further). With ``overlap_units``, each group after
    the first repeats that many trailing units of the previous one, while still advancing.
    """
    sizes = [size_of(u) for u in units]
    groups: list[list[int]] = []
    first = 0
    while first < len(units):
        total, last = sizes[first], first
        while last + 1 < len(units) and total + sizes[last + 1] <= max_size:
            last += 1
            total += sizes[last]
        groups.append(list(range(first, last + 1)))
        if last + 1 >= len(units):
            break
        first = max(first + 1, last + 1 - overlap_units)
    return groups


def content_elements(doc: ParsedDocument, skip_furniture: bool = True) -> list[Element]:
    return [e for e in doc.elements if not (skip_furniture and e.type in FURNITURE)]
