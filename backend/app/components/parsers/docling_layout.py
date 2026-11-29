"""Docling: an ML layout model, TableFormer table structure and optional OCR (IBM, MIT)."""

from __future__ import annotations

import io
import threading
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Parser
from app.components.parsers.layout import header_row_count
from app.core.builder import DocumentBuilder
from app.core.documents import BBox, ElementSource, ElementType, ParsedDocument
from app.core.tables import TableData, to_markdown
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

_CONVERTERS: dict[str, Any] = {}
_LOCK = threading.Lock()

_LABELS: dict[str, ElementType] = {
    "title": ElementType.TITLE,
    "section_header": ElementType.SECTION_HEADER,
    "text": ElementType.PARAGRAPH,
    "paragraph": ElementType.PARAGRAPH,
    "reference": ElementType.PARAGRAPH,
    "code": ElementType.PARAGRAPH,
    "list_item": ElementType.LIST_ITEM,
    "caption": ElementType.CAPTION,
    "footnote": ElementType.FOOTNOTE,
    "page_header": ElementType.HEADER,
    "page_footer": ElementType.FOOTER,
    "formula": ElementType.FORMULA,
    "table": ElementType.TABLE,
    "document_index": ElementType.TABLE,
    "picture": ElementType.FIGURE,
    "chart": ElementType.FIGURE,
}


_SKIP = {"empty_value", "grading_scale", "handwritten_text_region"}


class DoclingParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ocr: bool = Field(
        True,
        description="OCR regions without a text layer (scans, text inside images) with RapidOCR",
        json_schema_extra={"x-label": "OCR"},
    )
    force_full_page_ocr: bool = Field(
        False,
        description="OCR every page even where a text layer exists (slow; for broken text layers)",
        json_schema_extra={"x-label": "Force full-page OCR"},
    )
    table_mode: Literal["fast", "accurate", "off"] = Field(
        "fast",
        description="TableFormer model for table structure: accurate is slower on CPU",
        json_schema_extra={
            "x-label": "Table structure",
            "x-enum-labels": {"fast": "Fast", "accurate": "Accurate", "off": "Off"},
        },
    )


def _converter(params: DoclingParams) -> Any:
    """Build (and keep one) converter per setting; loading the models takes a few seconds."""
    key = params.model_dump_json()
    with _LOCK:
        if key not in _CONVERTERS:
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import (
                OcrMode,
                PdfPipelineOptions,
                RapidOcrOptions,
                TableFormerMode,
                TableStructureOptions,
            )
            from docling.document_converter import DocumentConverter, PdfFormatOption

            options = PdfPipelineOptions()
            options.do_ocr = params.ocr
            options.ocr_options = RapidOcrOptions(
                mode=OcrMode.FULL_PAGE if params.force_full_page_ocr else OcrMode.DEFAULT
            )
            options.do_table_structure = params.table_mode != "off"
            if params.table_mode != "off":
                options.table_structure_options = TableStructureOptions(
                    mode=TableFormerMode.ACCURATE
                    if params.table_mode == "accurate"
                    else TableFormerMode.FAST,
                    do_cell_matching=True,
                )
            _CONVERTERS.clear()  # keep only one set of models in memory
            _CONVERTERS[key] = DocumentConverter(
                format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
            )
        return _CONVERTERS[key]


def _table(item: Any) -> TableData | None:
    grid = getattr(getattr(item, "data", None), "grid", None)
    if not grid:
        return None
    rows = [[" ".join((cell.text or "").split()) for cell in row] for row in grid]
    header_rows = 0
    for row in grid:
        if row and all(getattr(cell, "column_header", False) for cell in row):
            header_rows += 1
        else:
            break
    if header_rows == 0:  # TableFormer often leaves header flags unset; fall back to a heuristic
        header_rows = header_row_count(rows)
    return TableData(rows=rows, header_rows=min(header_rows, max(len(rows) - 1, 0)))


@register_component
class DoclingParser(Parser):
    formats: ClassVar[frozenset[str]] = frozenset({"pdf", "docx", "pptx", "xlsx", "html"})
    meta = ComponentMeta(
        id="parser.docling",
        stage=Stage.PARSER,
        version="2",  # layout heuristics changed during Phase 2
        name="Docling (ML layout + TableFormer)",
        summary=(
            "Renders each page, finds titles, paragraphs, tables, figures, headers and footers "
            "with a layout model, rebuilds table grids with TableFormer and can OCR scans. Also "
            "reads DOCX, PPTX, XLSX and HTML."
        ),
        pros=[
            "Best table structure of the local options, including merged header cells",
            "Typed elements with boxes: headings, captions, footnotes, page headers and footers",
            "OCR is built in, so mixed born-digital and scanned documents work",
            "Permissive license (MIT); models run locally",
        ],
        cons=[
            "Seconds per page on CPU and about 1-2 GB of memory with the models loaded",
            "Installs PyTorch; the first run downloads the models (a few hundred MB)",
            "Charts become a 'picture': any labels are kept, but not which bar they belong to",
        ],
        best_for=["Reports and filings with real tables", "Mixed-format document collections"],
        latency=LatencyClass.SLOW,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT",
        phase=2,
        tags=["pdf", "layout", "tables", "ocr", "office", "html"],
        requires={"python_packages": ["docling"]},
    )
    Params = DoclingParams

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        from docling.datamodel.base_models import DocumentStream
        from docling_core.types.doc import ContentLayer

        params = DoclingParams.model_validate(self.params.model_dump())
        result = _converter(params).convert(DocumentStream(name=filename, stream=io.BytesIO(data)))
        doc = result.document
        builder = DocumentBuilder(self.meta.id, filename)
        sizes = {
            number: (float(page.size.width), float(page.size.height))
            for number, page in (doc.pages or {}).items()
        }
        ocr_used = params.ocr
        current_page = 0
        counts = {"tables": 0, "figures": 0}
        items = doc.iterate_items(
            included_content_layers={ContentLayer.BODY, ContentLayer.FURNITURE},
            traverse_pictures=True,  # text found inside pictures (scans, chart labels) is kept
        )
        for item, _depth in items:
            label = str(getattr(item, "label", "")).split(".")[-1].lower()
            # Unlisted labels (checkbox, key_value, form…) are usually misread text: keep it.
            kind = _LABELS.get(label, ElementType.PARAGRAPH)
            if label in _SKIP or (kind is ElementType.PARAGRAPH and not getattr(item, "text", "")):
                continue
            prov = item.prov[0] if getattr(item, "prov", None) else None
            page_no = prov.page_no if prov else max(current_page, 1)
            while current_page < page_no:  # open every page up to this one, even empty ones
                current_page += 1
                width, height = sizes.get(current_page, (None, None))
                builder.page(current_page, width, height)
            bbox = None
            if prov is not None and current_page in sizes:
                box = prov.bbox.to_top_left_origin(page_height=sizes[current_page][1])
                bbox = BBox(x0=box.l, y0=box.t, x1=box.r, y1=box.b)
            table = None
            if kind is ElementType.TABLE:
                table = _table(item)
                text = to_markdown(table) if table else item.export_to_markdown(doc=doc)
                counts["tables"] += 1
            elif kind is ElementType.FIGURE:
                caption = item.caption_text(doc) if hasattr(item, "caption_text") else ""
                text = f"[Figure: {caption}]" if caption else "[Figure]"
                counts["figures"] += 1
            else:
                text = getattr(item, "text", "") or ""
            level = getattr(item, "level", None) if kind is ElementType.SECTION_HEADER else None
            if kind is ElementType.SECTION_HEADER and level is not None:
                level += 1  # Docling's section levels start at 1; our titles are level 1
            builder.add(kind, text, bbox=bbox, level=level, table=table)
        while current_page < len(sizes):  # trailing empty pages
            current_page += 1
            builder.page(current_page, *sizes[current_page])
        for page in builder.build().pages:
            if page.char_count == 0 and page.number in sizes:
                builder.warn(f"Docling found no content on page {page.number}.")
        parsed = builder.build({**params.model_dump(), **counts, "status": str(result.status)})
        if ocr_used:
            _mark_ocr(parsed, data)
        return parsed


def _mark_ocr(parsed: ParsedDocument, data: bytes) -> None:
    """Docling doesn't say which text came from OCR; pages without a text layer must have."""
    if not data.startswith(b"%PDF"):
        return
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        scanned = {
            i + 1 for i, p in enumerate(pdf.pages) if len((p.extract_text() or "").strip()) < 20
        }
    for page in parsed.pages:
        if page.number in scanned:
            page.has_text_layer = False
    for element in parsed.elements:
        if element.page in scanned:
            element.source = ElementSource.OCR
