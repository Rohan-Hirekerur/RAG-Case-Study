"""Remove running headers and footers: typed by the parser, or found by repetition."""

from __future__ import annotations

import math
import re
from collections import Counter

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Transform
from app.core.builder import rebuild
from app.core.documents import Element, ElementType, ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

EDGE_LINES = 2  # lines at the top and bottom of each page that can be running text
_DIGITS = re.compile(r"\d+")


def line_key(line: str) -> str:
    """Page numbers differ from page to page, so digits are masked before comparing."""
    return _DIGITS.sub("#", " ".join(line.lower().split()))


class HeaderFooterParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remove_typed: bool = Field(
        True,
        description="Drop elements the parser labelled as page headers or footers",
        json_schema_extra={"x-label": "Remove labelled headers/footers"},
    )
    remove_repeating: bool = Field(
        True,
        description=(
            "Drop lines at the top or bottom of pages that repeat on many pages (works for "
            "parsers without labels, such as pypdf)"
        ),
        json_schema_extra={"x-label": "Remove repeating edge lines"},
    )
    min_share: float = Field(
        0.5,
        ge=0.2,
        le=1.0,
        description="A line must appear on at least this share of pages to count as running text",
        json_schema_extra={"x-label": "Minimum share of pages"},
    )


@register_component
class HeaderFooterTransform(Transform):
    meta = ComponentMeta(
        id="transform.header_footer",
        stage=Stage.TRANSFORM,
        name="Header and footer removal",
        summary=(
            "Drops running headers, footers and page numbers, using the parser's labels where it "
            "has them and lines repeated at page edges where it doesn't."
        ),
        pros=[
            "Stops the same boilerplate appearing in every chunk and every embedding",
            "Repetition detection works with any parser",
            "Instant and free",
        ],
        cons=[
            "Can remove useful repeated text, such as a confidentiality label you need for access "
            "control (Phase 8 reads labels before this step)",
            "Short documents give too few pages to detect repetition reliably",
        ],
        best_for=["Long reports and manuals with running headers"],
        latency=LatencyClass.INSTANT,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT (this project)",
        phase=2,
        tags=["cleanup"],
    )
    Params = HeaderFooterParams

    def transform(self, document: ParsedDocument, data: bytes) -> ParsedDocument:
        params = HeaderFooterParams.model_validate(self.params.model_dump())
        by_page: dict[int, list[Element]] = {}
        for element in document.elements:
            by_page.setdefault(element.page, []).append(element)

        repeated: set[str] = set()
        if params.remove_repeating and len(document.pages) >= 2:
            counts: Counter[str] = Counter()
            for elements in by_page.values():
                lines = [ln for e in elements for ln in e.text.split("\n") if ln.strip()]
                edge = lines[:EDGE_LINES] + lines[-EDGE_LINES:]
                counts.update({line_key(ln) for ln in edge})
            needed = max(2, math.ceil(params.min_share * len(document.pages)))
            repeated = {key for key, n in counts.items() if n >= needed}

        kept: list[Element] = []
        removed: list[str] = []
        for elements in by_page.values():
            edge_ids = {id(e) for e in elements[:EDGE_LINES] + elements[-EDGE_LINES:]}
            for element in elements:
                if params.remove_typed and element.type in (ElementType.HEADER, ElementType.FOOTER):
                    removed.append(element.text)
                    continue
                if repeated and id(element) in edge_ids:
                    lines = element.text.split("\n")
                    keep = [ln for ln in lines if line_key(ln) not in repeated or not ln.strip()]
                    removed += [ln for ln in lines if ln not in keep]
                    text = "\n".join(keep).strip("\n")
                    if not text.strip():
                        continue
                    if text != element.text:
                        element = element.model_copy(update={"text": text})
                kept.append(element)
        result = rebuild(document, kept)
        result.meta["header_footer"] = {
            "removed": len(removed),
            "examples": sorted({" ".join(r.split()) for r in removed})[:8],
        }
        return result
