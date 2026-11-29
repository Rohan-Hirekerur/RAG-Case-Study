"""pypdf: reads the PDF text layer in content-stream order. Fast, but blind to layout."""

from __future__ import annotations

import io
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Parser
from app.core.documents import Element, ElementType, Page, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

PAGE_SEPARATOR = "\n\n"
MIN_TEXT_CHARS = 20
# A block is a run of text without a blank line inside it.
_BLOCK = re.compile(r"(?:(?!\n\s*\n).)+", re.DOTALL)


class PypdfParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extraction_mode: Literal["plain", "layout"] = Field(
        "plain",
        description=(
            "plain follows the order text was drawn in the file; layout tries to keep the "
            "page's visual arrangement using spaces"
        ),
        json_schema_extra={
            "x-enum-labels": {"plain": "Plain (content order)", "layout": "Layout (spaced)"}
        },
    )


def _clean(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip("\n")


@register_component
class PypdfParser(Parser):
    meta = ComponentMeta(
        id="parser.pypdf",
        stage=Stage.PARSER,
        name="pypdf (text layer)",
        summary=(
            "Extracts the embedded text layer page by page, in the order the PDF draws it. "
            "No layout analysis, table detection or OCR."
        ),
        pros=[
            "Pure Python, tiny, very fast (milliseconds per page)",
            "Permissive license (BSD-3-Clause)",
            "Good enough for single-column prose",
        ],
        cons=[
            "Tables come out as loose numbers with no row or column structure",
            "Multi-column pages can interleave, and headers and footers repeat in the text",
            "Scanned pages have no text layer and come back empty",
            "No bounding boxes, so citations can't be highlighted precisely",
        ],
        best_for=["Born-digital prose documents", "A fast baseline to compare others against"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="BSD-3-Clause",
        phase=1,
        tags=["baseline", "pdf"],
        requires={"python_packages": ["pypdf"]},
    )
    Params = PypdfParams

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        from pypdf import PdfReader

        params = PypdfParams.model_validate(self.params.model_dump())
        reader = PdfReader(io.BytesIO(data))
        pages: list[Page] = []
        elements: list[Element] = []
        warnings: list[str] = []
        parts: list[str] = []
        offset = 0

        for number, pdf_page in enumerate(reader.pages, start=1):
            if number > 1:
                parts.append(PAGE_SEPARATOR)
                offset += len(PAGE_SEPARATOR)
            text = _clean(pdf_page.extract_text(extraction_mode=params.extraction_mode) or "")
            box = pdf_page.mediabox
            has_text = len(text.strip()) >= MIN_TEXT_CHARS
            if not has_text:
                warnings.append(
                    f"Page {number} has no usable text layer (a scan or an image). pypdf "
                    "cannot read it; OCR parsers arrive in Phase 2."
                )
            page_start = offset
            for match in _BLOCK.finditer(text):
                block = match.group(0)
                if block.strip():
                    elements.append(
                        Element(
                            type=ElementType.PARAGRAPH,
                            text=block,
                            page=number,
                            start=page_start + match.start(),
                            end=page_start + match.end(),
                        )
                    )
            parts.append(text)
            offset += len(text)
            pages.append(
                Page(
                    number=number,
                    width=float(box.width),
                    height=float(box.height),
                    start=page_start,
                    end=offset,
                    char_count=len(text),
                    has_text_layer=has_text,
                )
            )

        return ParsedDocument(
            parser_id=self.meta.id,
            filename=filename,
            pages=pages,
            elements=elements,
            canonical_text="".join(parts),
            warnings=warnings,
            meta={"extraction_mode": params.extraction_mode},
        )
