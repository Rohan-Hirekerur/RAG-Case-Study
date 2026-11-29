"""RapidOCR: PaddleOCR models on ONNX Runtime, reading text from rendered page images."""

from __future__ import annotations

import io
import threading
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Parser
from app.components.parsers.layout import Segment, Word, build_blocks, group_lines, split_line
from app.components.parsers.pdfplumber_layout import (
    PdfplumberParams,
    body_font_size,
    page_blocks,
)
from app.core.builder import MIN_TEXT_CHARS, DocumentBuilder
from app.core.documents import ElementSource, ParsedDocument
from app.core.render import iter_page_images
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

_ENGINE: Any = None
_ENGINE_LOCK = threading.Lock()


def ocr_engine() -> Any:
    """One shared engine; the models (about 15 MB) load on first use."""
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            from rapidocr import RapidOCR

            _ENGINE = RapidOCR(params={"Global.log_level": "error"})
        return _ENGINE


def ocr_words(image: Any, scale: float, min_confidence: float) -> list[Word]:
    """OCR one image; each detected text line becomes a Word in page points."""
    import numpy as np

    result = ocr_engine()(np.asarray(image.convert("RGB")))
    boxes = getattr(result, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return []
    words: list[Word] = []
    for box, text, score in zip(boxes, result.txts, result.scores, strict=False):
        if not text or not text.strip() or float(score) < min_confidence:
            continue
        xs = [float(p[0]) / scale for p in box]
        ys = [float(p[1]) / scale for p in box]
        words.append(
            Word(
                text=text.strip(),
                x0=min(xs),
                x1=max(xs),
                top=min(ys),
                bottom=max(ys),
                size=(max(ys) - min(ys)) * 0.8,
                confidence=float(score),
            )
        )
    return words


class RapidOcrParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pages: Literal["scanned_only", "all"] = Field(
        "scanned_only",
        description=(
            "scanned_only OCRs pages without a usable text layer and reads the rest with "
            "pdfplumber; all OCRs every page, to show what OCR does to born-digital text"
        ),
        json_schema_extra={
            "x-label": "Pages to OCR",
            "x-enum-labels": {"scanned_only": "Scanned pages only", "all": "Every page"},
        },
    )
    dpi: int = Field(
        200,
        ge=72,
        le=300,
        description="Render resolution; higher reads small print better but is slower",
        json_schema_extra={"x-label": "Resolution (DPI)"},
    )
    min_confidence: float = Field(
        0.5,
        ge=0,
        le=1,
        description="Drop recognised lines below this confidence",
        json_schema_extra={"x-label": "Minimum confidence"},
    )


@register_component
class RapidOcrParser(Parser):
    meta = ComponentMeta(
        id="parser.rapidocr",
        stage=Stage.PARSER,
        version="2",  # layout heuristics changed during Phase 2
        name="RapidOCR (scanned pages)",
        summary=(
            "Renders pages to images and reads them with PaddleOCR's detection and recognition "
            "models on ONNX Runtime. By default only pages without a text layer are OCR'd."
        ),
        pros=[
            "Recovers text from scans, photos and image-only pages",
            "Runs locally on CPU with small models (Apache-2.0)",
            "Gives a confidence score and a box for every line",
        ],
        cons=[
            "Seconds per page on CPU; slower at higher DPI",
            "Recognition errors (0/O, 1/l, dropped decimals) silently change numbers",
            "No table structure: a scanned table comes back as loose lines",
        ],
        best_for=["Documents that mix born-digital and scanned pages", "Faxes and photocopies"],
        latency=LatencyClass.MODERATE,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Apache-2.0",
        phase=2,
        tags=["pdf", "ocr"],
        requires={"python_packages": ["rapidocr", "pypdfium2", "pdfplumber"]},
    )
    Params = RapidOcrParams

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        import pdfplumber

        params = RapidOcrParams.model_validate(self.params.model_dump())
        builder = DocumentBuilder(self.meta.id, filename)
        layout = PdfplumberParams()
        scale = params.dpi / 72
        ocr_pages: list[int] = []

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            plumber_pages = list(pdf.pages)
            body = body_font_size(plumber_pages)
            needs_ocr = {
                i + 1
                for i, page in enumerate(plumber_pages)
                if params.pages == "all"
                or len((page.extract_text() or "").strip()) < MIN_TEXT_CHARS
            }
            images = dict(iter_page_images(data, params.dpi, needs_ocr)) if needs_ocr else {}
            for number, page in enumerate(plumber_pages, start=1):
                width, height = float(page.width), float(page.height)
                if number not in needs_ocr:
                    builder.page(number, width, height)
                    for block in page_blocks(page, layout, body):
                        builder.add(
                            block.type,
                            block.text,
                            bbox=block.bbox,
                            level=block.level,
                            table=block.table,
                        )
                    continue
                has_layer = len((page.extract_text() or "").strip()) >= MIN_TEXT_CHARS
                builder.page(number, width, height, has_text_layer=has_layer)
                words = ocr_words(images[number], scale, params.min_confidence)
                ocr_pages.append(number)
                if not words:
                    builder.warn(f"OCR found no text on page {number}.")
                    continue
                segments: list[Segment] = []
                gap = max(12.0, 2.5 * sorted(w.size for w in words)[len(words) // 2])
                for line in group_lines(words, tolerance=max(3.0, gap / 6)):
                    segments.extend(split_line(line, gap))
                for block in build_blocks(segments, page_height=height, columns="auto"):
                    builder.add(
                        block.type,
                        block.text,
                        bbox=block.bbox,
                        level=block.level,
                        source=ElementSource.OCR,
                        confidence=block.confidence,
                    )
        return builder.build({"ocr_pages": ocr_pages, **params.model_dump()})
