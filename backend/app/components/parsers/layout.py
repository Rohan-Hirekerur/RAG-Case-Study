"""Heuristic reading order for positioned text (pdfplumber words, OCR lines).

Steps: group words into lines; split lines at wide gaps (column gutters); find a two-column
layout; read full-width bands top to bottom and, inside a two-column band, the left column before
the right; merge nearby lines into blocks; label blocks as headings or running headers/footers.
Tables found separately are slotted into the same order by position.
"""

from __future__ import annotations

import itertools
import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.core.documents import BBox, ElementType
from app.core.tables import TableData

ColumnMode = Literal["auto", "single"]


@dataclass
class Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float = 10.0
    bold: bool = False
    confidence: float | None = None


@dataclass
class Segment:
    """A run of words on one line, or a placed table."""

    words: list[Word]
    table: TableData | None = None
    table_text: str = ""
    box: tuple[float, float, float, float] | None = None  # for tables and figures
    figure: bool = False

    @property
    def x0(self) -> float:
        return self.box[0] if self.box else min(w.x0 for w in self.words)

    @property
    def x1(self) -> float:
        return self.box[2] if self.box else max(w.x1 for w in self.words)

    @property
    def top(self) -> float:
        return self.box[1] if self.box else min(w.top for w in self.words)

    @property
    def bottom(self) -> float:
        return self.box[3] if self.box else max(w.bottom for w in self.words)

    @property
    def text(self) -> str:
        if self.figure:
            return "[Figure]"
        return self.table_text if self.table else " ".join(w.text for w in self.words)

    @property
    def size(self) -> float:
        return statistics.median(w.size for w in self.words) if self.words else 0

    @property
    def bold(self) -> bool:
        return bool(self.words) and all(w.bold for w in self.words)


@dataclass
class Block:
    type: ElementType
    text: str
    bbox: BBox
    level: int | None = None
    table: TableData | None = None
    confidence: float | None = None
    segments: list[Segment] = field(default_factory=list)


def group_lines(words: Sequence[Word], tolerance: float = 3.0) -> list[list[Word]]:
    """Words whose vertical centres are within ``tolerance`` points form one line."""
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda w: ((w.top + w.bottom) / 2, w.x0)):
        centre = (word.top + word.bottom) / 2
        if lines:
            last = lines[-1]
            last_centre = statistics.fmean((w.top + w.bottom) / 2 for w in last)
            if abs(centre - last_centre) <= tolerance:
                last.append(word)
                continue
        lines.append([word])
    return [sorted(line, key=lambda w: w.x0) for line in lines]


def split_line(line: list[Word], min_gap: float) -> list[Segment]:
    segments: list[Segment] = [Segment([line[0]])]
    for previous, word in itertools.pairwise(line):
        if word.x0 - previous.x1 > min_gap:
            segments.append(Segment([word]))
        else:
            segments[-1].words.append(word)
    return segments


def _gutter(segments: Sequence[Segment], left: float, right: float) -> float | None:
    """The x of a column gutter if enough text sits wholly on each side of the middle."""
    middle = (left + right) / 2
    width = right - left
    narrow = [s for s in segments if s.words and s.x1 - s.x0 < width * 0.55]
    lefts = [s for s in narrow if s.x1 < middle + width * 0.05]
    rights = [s for s in narrow if s.x0 > middle - width * 0.05]
    if len(lefts) < 3 or len(rights) < 3:
        return None
    gap_start = max(s.x1 for s in lefts)
    gap_end = min(s.x0 for s in rights)
    return (gap_start + gap_end) / 2 if gap_end > gap_start else None


def reading_order(segments: list[Segment], mode: ColumnMode) -> list[tuple[Segment, int]]:
    """Segments in reading order, each with its column (0 = full width or left, 1 = right)."""
    if not segments:
        return []
    left = min(s.x0 for s in segments)
    right = max(s.x1 for s in segments)
    gutter = _gutter(segments, left, right) if mode == "auto" else None
    ordered = sorted(segments, key=lambda s: (s.top, s.x0))
    if gutter is None:
        return [(s, 0) for s in ordered]

    result: list[tuple[Segment, int]] = []
    band: list[Segment] = []

    def flush() -> None:
        result.extend((s, 0) for s in band if s.x1 <= gutter)
        result.extend((s, 1) for s in band if s.x1 > gutter)
        band.clear()

    for segment in ordered:
        if segment.x0 < gutter < segment.x1:  # crosses the gutter: a full-width element
            flush()
            result.append((segment, 0))
        else:
            band.append(segment)
    flush()
    return result


_NUMERIC = re.compile(r"^[\s$€£(+-]*\d[\d,.]*\s*%?\)?$")


def header_row_count(rows: Sequence[Sequence[str | None]], cap: int = 3) -> int:
    """Leading rows with no numeric cells (years like FY2025 don't count as numbers)."""
    count = 0
    for row in rows[:cap]:
        cells = [(c or "").strip() for c in row]
        if any(_NUMERIC.match(c) and not re.fullmatch(r"(?:FY)?\d{4}", c) for c in cells if c):
            break
        count += 1
    return max(1, min(count, len(rows) - 1)) if len(rows) > 1 else 0


def fill_merged(rows: Sequence[Sequence[str | None]], header_rows: int) -> list[list[str]]:
    """pdfplumber gives None for cells covered by a merged cell; repeat header text across them."""
    filled: list[list[str]] = []
    for index, row in enumerate(rows):
        out: list[str] = []
        for col, cell in enumerate(row):
            if cell is None and index < header_rows and col > 0 and out:
                out.append(out[-1])
            else:
                out.append(" ".join((cell or "").split()))
        filled.append(out)
    return filled


def build_blocks(
    segments: list[Segment],
    *,
    page_height: float,
    columns: ColumnMode = "auto",
    running_margin: float = 50.0,
) -> list[Block]:
    """Merge ordered segments into typed blocks."""
    text_sizes = [s.size for s in segments if not s.table and s.words]
    body_size = statistics.median(text_sizes) if text_sizes else 10.0
    blocks: list[Block] = []
    previous: tuple[Segment, int] | None = None

    for segment, column in reading_order(segments, columns):
        if segment.table or segment.figure:
            blocks.append(
                Block(
                    ElementType.FIGURE if segment.figure else ElementType.TABLE,
                    segment.text,
                    BBox(x0=segment.x0, y0=segment.top, x1=segment.x1, y1=segment.bottom),
                    table=segment.table,
                    segments=[segment],
                )
            )
            previous = None
            continue
        kind = _classify(segment, body_size, page_height, running_margin)
        last = blocks[-1] if blocks else None
        if (
            last is not None
            and previous is not None
            and kind is ElementType.PARAGRAPH
            and last.type is ElementType.PARAGRAPH
            and previous[1] == column
            and 0 <= segment.top - previous[0].bottom < max(segment.size, 6) * 0.9
            and abs(segment.size - previous[0].size) < 1
        ):
            last.text += "\n" + segment.text
            last.segments.append(segment)
            last.bbox = BBox(
                x0=min(last.bbox.x0, segment.x0),
                y0=min(last.bbox.y0, segment.top),
                x1=max(last.bbox.x1, segment.x1),
                y1=max(last.bbox.y1, segment.bottom),
            )
        else:
            level = (
                1
                if kind is ElementType.TITLE
                else 2
                if kind is ElementType.SECTION_HEADER
                else None
            )
            blocks.append(
                Block(
                    kind,
                    segment.text,
                    BBox(x0=segment.x0, y0=segment.top, x1=segment.x1, y1=segment.bottom),
                    level=level,
                    segments=[segment],
                )
            )
        previous = (segment, column)

    for block in blocks:
        confidences = [w.confidence for s in block.segments for w in s.words if w.confidence]
        if confidences:
            block.confidence = round(statistics.fmean(confidences), 3)
        if block.type is ElementType.PARAGRAPH and _LIST_ITEM.match(block.text):
            block.type = ElementType.LIST_ITEM
    return blocks


_LIST_ITEM = re.compile(r"^\s*(?:[-•▪*]|\d{1,2}[.)])\s+")


def _classify(
    segment: Segment, body_size: float, page_height: float, running_margin: float
) -> ElementType:
    if segment.bottom < running_margin:
        return ElementType.HEADER
    if segment.top > page_height - running_margin:
        return ElementType.FOOTER
    short = len(segment.text) < 90
    if short and segment.size >= body_size * 1.5:
        return ElementType.TITLE
    if short and (segment.size >= body_size * 1.15 or (segment.bold and len(segment.text) < 60)):
        return ElementType.SECTION_HEADER
    return ElementType.PARAGRAPH
