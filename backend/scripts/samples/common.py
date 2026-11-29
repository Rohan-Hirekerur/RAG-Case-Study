"""Shared building blocks for the synthetic sample documents.

Everything here is deterministic (reportlab's ``invariant`` mode, seeded noise), so running the
generator twice produces byte-identical PDFs and the golden sets never drift from them.
"""

from __future__ import annotations

import io
import json
import random
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Table, TableStyle

PAGE_W, PAGE_H = A4
MARGIN = 54

ItemType = Literal["factoid", "table", "multi_hop", "unanswerable", "global"]


@dataclass
class GoldItem:
    id: str
    question: str
    type: ItemType
    reference_answer: str
    evidence: list[str] = field(default_factory=list)
    key_facts: list[str] = field(default_factory=list)
    page: int | None = None
    # Why a naive pipeline is expected to fail here (empty when it should succeed).
    trap: str | None = None


@dataclass
class GoldSet:
    id: str
    title: str
    domain: str
    document: str
    description: str
    traps: list[str]
    items: list[GoldItem]

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def write_goldset(goldset: GoldSet, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{goldset.id}.json"
    path.write_text(json.dumps(goldset.to_json(), indent=2, ensure_ascii=False) + "\n", "utf-8")
    return path


def styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    body = ParagraphStyle("Body", parent=base["BodyText"], fontSize=9.5, leading=13)
    return {
        "title": ParagraphStyle(
            "Title", parent=base["Title"], fontSize=22, leading=27, spaceAfter=10
        ),
        "subtitle": ParagraphStyle(
            "Subtitle", parent=body, fontSize=12, leading=16, alignment=TA_CENTER
        ),
        "h1": ParagraphStyle("H1", parent=base["Heading1"], fontSize=15, leading=19, spaceAfter=6),
        "h2": ParagraphStyle("H2", parent=base["Heading2"], fontSize=11.5, leading=15),
        "body": body,
        "small": ParagraphStyle("Small", parent=body, fontSize=7.5, leading=10),
        "caption": ParagraphStyle(
            "Caption", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#555555")
        ),
        "warning": ParagraphStyle(
            "Warning",
            parent=body,
            backColor=colors.HexColor("#FFF4E5"),
            borderColor=colors.HexColor("#E65100"),
            borderWidth=1,
            borderPadding=6,
            spaceBefore=6,
            spaceAfter=10,
        ),
    }


def grid_table(rows: Sequence[Sequence[str]], col_widths: Sequence[float]) -> Table:
    """An ordinary row-by-row table (reportlab draws it in reading order)."""
    table = Table([list(r) for r in rows], colWidths=list(col_widths), repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 8.5),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF4")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9AA5B1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


@dataclass
class HeaderCell:
    text: str
    col: int
    row: int
    colspan: int = 1
    rowspan: int = 1


class OutOfOrderTable(Flowable):
    """A table with merged header cells whose text is written out of reading order.

    A PDF's text layer is simply the order things were drawn. Design and layout tools often draw
    table cells in layer or edit order, so the page looks perfect while a text-layer parser such
    as pypdf reads the cells back as a jumble. ``order`` picks the trap: ``"columns"`` writes
    column by column; ``"layered"`` writes cells in a fixed pseudo-random order. Blank cells draw
    nothing, so counting positions cannot recover the rows either. Layout-aware parsers (Phase 2)
    sort text by its coordinates and get the table back.
    """

    def __init__(
        self,
        headers: Sequence[HeaderCell],
        header_rows: int,
        body: Sequence[Sequence[str]],
        col_widths: Sequence[float],
        row_height: float = 16,
        bold_last_row: bool = True,
        order: Literal["columns", "layered"] = "layered",
        seed: int = 11,
    ) -> None:
        super().__init__()
        self.headers = list(headers)
        self.header_rows = header_rows
        self.body = [list(r) for r in body]
        self.col_widths = list(col_widths)
        self.row_height = row_height
        self.bold_last_row = bold_last_row
        self.order = order
        self.seed = seed

    def wrap(self, avail_width: float, avail_height: float) -> tuple[float, float]:
        rows = self.header_rows + len(self.body)
        return sum(self.col_widths), rows * self.row_height

    def _x(self, col: int) -> float:
        return sum(self.col_widths[:col])

    def draw(self) -> None:
        c = self.canv
        rh = self.row_height
        total_rows = self.header_rows + len(self.body)
        height = total_rows * rh
        width = sum(self.col_widths)
        top = height

        c.setFillColor(colors.HexColor("#E8EEF4"))
        c.rect(0, top - self.header_rows * rh, width, self.header_rows * rh, stroke=0, fill=1)
        c.setStrokeColor(colors.HexColor("#9AA5B1"))
        c.setLineWidth(0.4)
        c.rect(0, 0, width, height, stroke=1, fill=0)
        for r in range(self.header_rows, total_rows):
            c.line(0, top - r * rh, width, top - r * rh)
        for col in range(1, len(self.col_widths)):
            c.line(self._x(col), 0, self._x(col), top - self.header_rows * rh)
        for cell in self.headers:  # header borders respect the merged spans
            x0, x1 = self._x(cell.col), self._x(cell.col + cell.colspan)
            y1 = top - cell.row * rh
            y0 = y1 - cell.rowspan * rh
            c.rect(x0, y0, x1 - x0, y1 - y0, stroke=1, fill=0)

        # (font, x, y, text, align) for every non-blank cell, collected column by column.
        ops: list[tuple[str, float, float, str, str]] = []
        for col in range(len(self.col_widths)):
            for cell in (h for h in self.headers if h.col == col):
                x0, x1 = self._x(cell.col), self._x(cell.col + cell.colspan)
                y_mid = top - (cell.row + cell.rowspan / 2) * rh
                ops.append(("Helvetica-Bold", (x0 + x1) / 2, y_mid - 3, cell.text, "centre"))
            for r, row in enumerate(self.body):
                if not row[col]:
                    continue  # blank cells draw nothing, like most report generators
                last = r == len(self.body) - 1 and self.bold_last_row
                font = "Helvetica-Bold" if last else "Helvetica"
                y = top - (self.header_rows + r + 0.5) * rh - 3
                if col == 0:
                    ops.append((font, 4, y, row[col], "left"))
                else:
                    ops.append((font, self._x(col + 1) - 5, y, row[col], "right"))
        if self.order == "layered":
            random.Random(self.seed).shuffle(ops)

        c.setFillColor(colors.black)
        for font, x, y, text, align in ops:
            c.setFont(font, 8.5)
            if align == "centre":
                c.drawCentredString(x, y, text)
            elif align == "right":
                c.drawRightString(x, y, text)
            else:
                c.drawString(x, y, text)


class ImageFlowable(Flowable):
    """Draws a PIL image scaled to a width; used for the 'scanned' page."""

    def __init__(self, image: Any, width: float) -> None:
        super().__init__()
        self.image = image
        self.width = width
        self.height = width * image.height / image.width

    def wrap(self, avail_width: float, avail_height: float) -> tuple[float, float]:
        return self.width, self.height

    def draw(self) -> None:
        buffer = io.BytesIO()
        self.image.save(buffer, format="PNG", optimize=True)
        buffer.seek(0)
        self.canv.drawImage(ImageReader(buffer), 0, 0, self.width, self.height)


def scanned_image(lines: Sequence[tuple[str, int, bool]], seed: int) -> Any:
    """Render text lines as a slightly rotated, speckled greyscale 'scan' (no text layer).

    ``lines`` are (text, font size in px, bold) tuples; an empty text adds vertical space.
    """
    from pathlib import Path as _Path

    import reportlab
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    fonts_dir = _Path(reportlab.__file__).parent / "fonts"
    width, height = 1240, 1600
    image = Image.new("L", (width, height), 246)
    draw = ImageDraw.Draw(image)
    y = 90
    for text, size, bold in lines:
        if not text:
            y += size
            continue
        font = ImageFont.truetype(str(fonts_dir / ("VeraBd.ttf" if bold else "Vera.ttf")), size)
        draw.text((100, y), text, fill=28, font=font)
        y += int(size * 1.55)
    rng = random.Random(seed)
    for _ in range(2600):  # dust and toner speckles
        x, yy = rng.randrange(width), rng.randrange(height)
        draw.point((x, yy), fill=rng.randrange(120, 200))
    image = image.rotate(0.7, resample=Image.Resampling.BICUBIC, fillcolor=246)
    return image.filter(ImageFilter.GaussianBlur(0.6))


PageDecorator = Callable[[Canvas, Any], None]


def header_footer(title: str, label: str | None = None) -> PageDecorator:
    """Repeated running header and footer, the kind that pollutes naive chunks."""

    def decorate(canvas: Canvas, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(MARGIN, PAGE_H - 32, title)
        if label:
            canvas.setFillColor(colors.HexColor("#B71C1C"))
            canvas.drawRightString(PAGE_W - MARGIN, PAGE_H - 32, label)
            canvas.setFillColor(colors.HexColor("#666666"))
        canvas.line(MARGIN, PAGE_H - 36, PAGE_W - MARGIN, PAGE_H - 36)
        canvas.drawString(
            MARGIN, 30, "Synthetic document generated for the RAG Playground case study"
        )
        canvas.drawRightString(PAGE_W - MARGIN, 30, f"Page {doc.page}")
        canvas.restoreState()

    return decorate
