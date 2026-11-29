"""pdfplumber: positioned characters, heuristic reading order and ruled-table detection."""

from __future__ import annotations

import io
from collections import Counter
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Parser
from app.components.parsers.layout import (
    Block,
    ColumnMode,
    Segment,
    Word,
    build_blocks,
    fill_merged,
    group_lines,
    header_row_count,
    split_line,
    split_stacked_rows,
)
from app.core.builder import DocumentBuilder
from app.core.documents import ElementType, ParsedDocument
from app.core.tables import TableData, to_markdown
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


class PdfplumberParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table_strategy: Literal["lines", "text", "none"] = Field(
        "lines",
        description=(
            "lines finds tables from their ruling lines; text guesses columns from aligned "
            "words (finds borderless tables, but also false ones); none skips table detection"
        ),
        json_schema_extra={
            "x-label": "Table detection",
            "x-enum-labels": {
                "lines": "Ruling lines",
                "text": "Aligned text",
                "none": "Off",
            },
        },
    )
    columns: ColumnMode = Field(
        "auto",
        description="auto detects two-column pages and reads the left column first",
        json_schema_extra={
            "x-label": "Columns",
            "x-enum-labels": {"auto": "Detect two columns", "single": "Single column"},
        },
    )
    running_margin: float = Field(
        50,
        ge=0,
        le=150,
        description="Text this close (in points) to the top or bottom edge is a header or footer",
        json_schema_extra={"x-label": "Header/footer margin (pt)"},
    )


MIN_FIGURE_POINTS = 24  # smaller images are icons, bullets or rules


def _words(page: Any) -> list[Word]:
    raw = page.extract_words(extra_attrs=["size", "fontname"], keep_blank_chars=False)
    return [
        Word(
            text=w["text"],
            x0=float(w["x0"]),
            x1=float(w["x1"]),
            top=float(w["top"]),
            bottom=float(w["bottom"]),
            size=float(w.get("size") or 10),
            bold="bold" in str(w.get("fontname", "")).lower(),
        )
        for w in raw
    ]


def _inside(word: Word, box: tuple[float, float, float, float]) -> bool:
    cx, cy = (word.x0 + word.x1) / 2, (word.top + word.bottom) / 2
    return box[0] <= cx <= box[2] and box[1] <= cy <= box[3]


def body_font_size(pages: Any) -> float | None:
    """The most common character size in the document: its body text."""
    sizes = Counter(round(float(c.get("size") or 0), 1) for page in pages for c in page.chars)
    sizes.pop(0.0, None)
    return sizes.most_common(1)[0][0] if sizes else None


def page_blocks(page: Any, params: PdfplumberParams, body_size: float | None = None) -> list[Block]:
    """Typed blocks, in reading order, for one pdfplumber page."""
    segments: list[Segment] = []
    boxes: list[tuple[float, float, float, float]] = []
    if params.table_strategy != "none":
        settings = {
            "vertical_strategy": params.table_strategy,
            "horizontal_strategy": params.table_strategy,
        }
        for table in page.find_tables(settings):
            rows = split_stacked_rows(table.extract())
            if len(rows) < 2 or max(len(r) for r in rows) < 2:
                continue
            header_rows = header_row_count(rows)
            grid = TableData(rows=fill_merged(rows, header_rows), header_rows=header_rows)
            x0, top, x1, bottom = (float(v) for v in table.bbox)
            boxes.append((x0, top, x1, bottom))
            segments.append(
                Segment([], table=grid, table_text=to_markdown(grid), box=(x0, top, x1, bottom))
            )
    for image in page.images:
        x0, top, x1, bottom = (float(image[k]) for k in ("x0", "top", "x1", "bottom"))
        if x1 - x0 >= MIN_FIGURE_POINTS and bottom - top >= MIN_FIGURE_POINTS:
            segments.append(Segment([], box=(x0, top, x1, bottom), figure=True))
    words = [w for w in _words(page) if not any(_inside(w, b) for b in boxes)]
    if words:
        gap = max(12.0, 2.5 * sorted(w.size for w in words)[len(words) // 2])
        for line in group_lines(words):
            segments.extend(split_line(line, gap))
    return build_blocks(
        segments,
        page_height=float(page.height),
        columns=params.columns,
        running_margin=params.running_margin,
        body_size=body_size,
    )


@register_component
class PdfplumberParser(Parser):
    meta = ComponentMeta(
        id="parser.pdfplumber",
        stage=Stage.PARSER,
        version="2",  # layout heuristics changed during Phase 2
        name="pdfplumber (layout heuristics)",
        summary=(
            "Reads every character with its position, rebuilds lines and columns by geometry and "
            "detects tables from ruling lines. No machine learning and no OCR."
        ),
        pros=[
            "Reading order comes from positions, not drawing order, so shuffled text is fixed",
            "Finds ruled tables and keeps rows together; gives a box for every element",
            "Pure Python, permissive license (MIT), well under a second per page",
        ],
        cons=[
            "Heuristics: borderless tables, complex columns and rotated text can go wrong",
            "Merged cells and multi-row headers need guesswork",
            "Scanned pages and charts drawn as images still come back empty",
        ],
        best_for=["Born-digital reports with ruled tables", "Cheap layout-aware parsing"],
        latency=LatencyClass.FAST,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT",
        phase=2,
        tags=["pdf", "layout", "tables"],
        requires={"python_packages": ["pdfplumber"]},
    )
    Params = PdfplumberParams

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        import pdfplumber

        params = PdfplumberParams.model_validate(self.params.model_dump())
        builder = DocumentBuilder(self.meta.id, filename)
        tables_found = 0
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            body = body_font_size(pdf.pages)
            for number, page in enumerate(pdf.pages, start=1):
                builder.page(number, float(page.width), float(page.height))
                blocks = page_blocks(page, params, body)
                if not any(b.type is not ElementType.FIGURE for b in blocks):
                    builder.warn(
                        f"Page {number} has no text layer (a scan or an image). pdfplumber "
                        "cannot read it; try an OCR parser."
                    )
                for block in blocks:
                    tables_found += block.table is not None
                    builder.add(
                        block.type,
                        block.text,
                        bbox=block.bbox,
                        level=block.level,
                        table=block.table,
                    )
        return builder.build({"tables_found": tables_found, **params.model_dump()})
