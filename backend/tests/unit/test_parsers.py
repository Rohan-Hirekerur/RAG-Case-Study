"""Phase 2 parsers and helpers: tables, the document builder, layout and Markdown splitting."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from app.components.base import ParseContext
from app.components.parsers.layout import (
    Segment,
    Word,
    build_blocks,
    fill_merged,
    header_row_count,
    reading_order,
)
from app.components.parsers.markdown_blocks import markdown_blocks
from app.components.parsers.vlm_page import VlmPageParser, parse_page_spec
from app.core.builder import DocumentBuilder, rebuild
from app.core.documents import ElementSource, ElementType
from app.core.tables import TableData, render_table
from app.eval.goldsets import load_goldsets
from app.eval.matcher import contains_evidence
from app.llm.gateway import ChatOutcome, ResolvedModel
from app.registry import registry
from app.settings import Settings

SAMPLES = Path(os.environ.get("SAMPLES_DIR", "/samples"))
needs_samples = pytest.mark.skipif(
    not (SAMPLES / "documents").is_dir(), reason="sample documents not mounted"
)

TABLE = TableData(
    rows=[
        ["Segment", "Revenue", "Revenue", "Margin"],
        ["", "FY2025", "FY2024", "FY2025"],
        ["Cloud Services", "412.6", "371.9", "18.4%"],
        ["Total", "1,284.6", "", "14.2%"],
    ],
    header_rows=2,
)


def test_table_formats_keep_rows_together() -> None:
    md = render_table(TABLE, "markdown")
    assert md.splitlines()[0] == "| Segment | Revenue FY2025 | Revenue FY2024 | Margin FY2025 |"
    assert "| Cloud Services | 412.6 | 371.9 | 18.4% |" in md
    assert "<th>FY2024</th>" in render_table(TABLE, "html")
    assert "Cloud Services 412.6 371.9 18.4%" in render_table(TABLE, "flattened")
    sentences = render_table(TABLE, "row_sentences").splitlines()
    assert sentences[0] == (
        "Segment: Cloud Services; Revenue FY2025: 412.6; Revenue FY2024: 371.9; "
        "Margin FY2025: 18.4%."
    )
    assert "Revenue FY2024" not in sentences[1]  # blank cells are left out


def test_builder_offsets_sections_and_text_layer() -> None:
    builder = DocumentBuilder("parser.test", "x.pdf")
    builder.page(1, 600, 800)
    builder.add(ElementType.HEADER, "Running header")
    builder.add(ElementType.TITLE, "Report")
    builder.add(ElementType.SECTION_HEADER, "Results", level=2)
    builder.add(ElementType.PARAGRAPH, "Revenue grew strongly this year.")
    builder.page(2, 600, 800)
    builder.add(ElementType.PARAGRAPH, "Scanned words", source=ElementSource.OCR)
    doc = builder.build()
    for element in doc.elements:
        assert doc.canonical_text[element.start : element.end] == element.text
    assert doc.elements[3].section_path == ["Report", "Results"]
    assert doc.elements[0].section_path == []  # running text isn't in a section
    assert [p.has_text_layer for p in doc.pages] == [True, False]
    assert doc.pages_for_span(doc.elements[4].start, doc.elements[4].end) == [2]

    dropped = rebuild(doc, [e for e in doc.elements if e.type is not ElementType.HEADER])
    assert dropped.canonical_text.startswith("Report\n\nResults")
    assert [p.number for p in dropped.pages] == [1, 2]


def test_header_rows_and_merged_cells() -> None:
    rows: list[list[str | None]] = [
        ["Segment", "Revenue", None],
        [None, "FY2025", "FY2024"],
        ["Cloud", "412.6", "371.9"],
    ]
    assert header_row_count(rows) == 2
    assert fill_merged(rows, 2)[0] == ["Segment", "Revenue", "Revenue"]
    assert fill_merged(rows, 2)[2] == ["Cloud", "412.6", "371.9"]


def _seg(text: str, x0: float, top: float, width: float = 200, size: float = 10) -> Segment:
    return Segment([Word(text, x0, x0 + width, top, top + size, size)])


def test_two_column_pages_read_left_column_first() -> None:
    segments = [_seg("Title across the page", 50, 60, width=500, size=16)]
    segments += [_seg(f"left {i}", 50, 100 + 14 * i) for i in range(4)]
    segments += [_seg(f"right {i}", 320, 100 + 14 * i) for i in range(4)]
    order = [s.text for s, _ in reading_order(segments, "auto")]
    assert order[:6] == ["Title across the page", "left 0", "left 1", "left 2", "left 3", "right 0"]
    single = [s.text for s, _ in reading_order(segments, "single")]
    assert single[1:3] == ["left 0", "right 0"]  # interleaved, as a naive reader does

    blocks = build_blocks(segments, page_height=800)
    assert [b.type for b in blocks] == [
        ElementType.TITLE,
        ElementType.PARAGRAPH,
        ElementType.PARAGRAPH,
    ]
    assert blocks[1].text == "left 0\nleft 1\nleft 2\nleft 3"


def test_markdown_blocks() -> None:
    blocks = markdown_blocks(
        "# Report\n\nSome \\$5 text\nwraps.\n\n- one\n- two\n\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n\n![Chart of sales](x.png)\n"
        "<!-- Slide number: 2 -->\n## Next"
    )
    assert [b.type for b in blocks] == [
        ElementType.TITLE,
        ElementType.PARAGRAPH,
        ElementType.LIST_ITEM,
        ElementType.LIST_ITEM,
        ElementType.TABLE,
        ElementType.FIGURE,
        ElementType.SECTION_HEADER,
    ]
    assert blocks[1].text == "Some $5 text\nwraps."
    assert blocks[4].table is not None and blocks[4].table.rows == [["A", "B"], ["1", "2"]]
    assert blocks[5].text == "[Figure: Chart of sales]"
    assert blocks[6].page == 2


def test_blank_markdown_header_row_is_replaced() -> None:
    (block,) = markdown_blocks("|  |  |\n|---|---|\n| City | Rate |\n| Paris | $120 |")
    assert block.table is not None
    assert block.table.rows == [["City", "Rate"], ["Paris", "$120"]]
    assert block.table.header_rows == 1


def test_office_files(settings: Settings) -> None:
    """DOCX through MarkItDown (with its pre-processing guard) and PPTX one page per slide."""
    import io

    from docx import Document
    from pptx import Presentation

    registry.discover()
    doc = Document()
    doc.add_heading("Expenses", 1)
    doc.add_paragraph("Per diem is $95.")
    table = doc.add_table(rows=2, cols=2)
    for (r, c), text in {(0, 0): "City", (0, 1): "Rate", (1, 0): "Paris", (1, 1): "$120"}.items():
        table.cell(r, c).text = text
    docx = io.BytesIO()
    doc.save(docx)
    parsed: Any = registry.create("parser.markitdown", {}, settings).parse(  # type: ignore[attr-defined]
        docx.getvalue(), "expenses.docx"
    )
    assert [e.type for e in parsed.elements] == [
        ElementType.TITLE,
        ElementType.PARAGRAPH,
        ElementType.TABLE,
    ]
    assert parsed.elements[2].table.rows == [["City", "Rate"], ["Paris", "$120"]]

    deck = Presentation()
    for title in ("Q1 results", "Q2 outlook"):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
    pptx = io.BytesIO()
    deck.save(pptx)
    slides: Any = registry.create("parser.markitdown", {}, settings).parse(  # type: ignore[attr-defined]
        pptx.getvalue(), "deck.pptx"
    )
    assert [p.number for p in slides.pages] == [1, 2]
    assert [(e.page, e.text) for e in slides.elements] == [(1, "Q1 results"), (2, "Q2 outlook")]


def test_page_spec() -> None:
    assert parse_page_spec("1, 3-4,9", 5) == [1, 3, 4]
    assert parse_page_spec("x,0", 5) == []


def _survival(parser_id: str, sample: str, settings: Settings, **params: Any) -> tuple[Any, dict]:
    goldset = load_goldsets(SAMPLES)[sample]
    data = (SAMPLES / "documents" / goldset.document).read_bytes()
    registry.discover()
    parser: Any = registry.create(parser_id, params, settings)
    doc = parser.parse(data, goldset.document)
    quotes = {q for item in goldset.items for q in item.evidence}
    return doc, {q: contains_evidence(doc.canonical_text, q) for q in quotes}


@needs_samples
def test_pdfplumber_recovers_the_scrambled_finance_table(settings: Settings) -> None:
    doc, found = _survival("parser.pdfplumber", "finance", settings)
    assert found["Cloud Services 412.6 371.9 18.4% 15.1%"]
    assert not found["Q3 331.2"]  # chart labels float apart from their bars
    tables = [e for e in doc.elements if e.type is ElementType.TABLE]
    assert len(tables) == 1 and tables[0].table is not None and tables[0].bbox is not None
    assert tables[0].table.header_rows == 2  # 'Revenue ($M)' spans FY2025 and FY2024
    assert ["Cloud Services", "412.6", "371.9¹", "18.4%", "15.1%"] in tables[0].table.rows
    assert {e.type for e in doc.elements} >= {ElementType.HEADER, ElementType.FOOTER}


@needs_samples
def test_pypdf_loses_what_pdfplumber_keeps(settings: Settings) -> None:
    _, found = _survival("parser.pypdf", "finance", settings)
    assert not found["Cloud Services 412.6 371.9 18.4% 15.1%"]


@needs_samples
def test_pdfplumber_marks_the_scan_as_a_figure(settings: Settings) -> None:
    doc, found = _survival("parser.pdfplumber", "manual", settings)
    assert not found["E2 Low inlet pressure - check that the supply valve is fully open"]
    page5 = [e for e in doc.elements if e.page == 5]
    assert [e.type for e in page5] == [ElementType.FIGURE]
    assert doc.pages[4].has_text_layer is False


@needs_samples
def test_rapidocr_reads_the_scanned_page(settings: Settings) -> None:
    doc, found = _survival("parser.rapidocr", "manual", settings)
    assert all(found.values())
    ocr = [e for e in doc.elements if e.source is ElementSource.OCR]
    assert ocr and {e.page for e in ocr} == {5}
    assert all(e.confidence and 0 < e.confidence <= 1 for e in ocr)
    assert doc.meta["ocr_pages"] == [5]


@needs_samples
@pytest.mark.integration
def test_docling_keeps_tables_and_ocrs_scans(settings: Settings) -> None:
    doc, found = _survival("parser.docling", "manual", settings)
    assert all(found.values())
    assert any(e.type is ElementType.TABLE and e.table for e in doc.elements)
    assert any(e.source is ElementSource.OCR for e in doc.elements if e.page == 5)


class FakeVisionGateway:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls: list[list[dict[str, Any]]] = []

    def resolve_vision(self, provider: str, model: str) -> ResolvedModel:
        return ResolvedModel(provider="fake", provider_name="Fake", model="eye", egress="local")

    async def stream(self, resolved: ResolvedModel, messages: Any, **_: Any) -> ChatOutcome:
        self.calls.append(messages)
        return ChatOutcome(text=self.reply, provider="fake", model="eye", latency_ms=1)


@needs_samples
async def test_vlm_parser_sends_only_capped_pages(settings: Settings) -> None:
    gateway = FakeVisionGateway(
        "```markdown\n# Chart\n\n| Quarter | Revenue |\n|---|---|\n| Q3 | 331.2 |\n```"
    )
    parser = VlmPageParser(VlmPageParser.parse_params({"max_pages": 1}), settings)
    data = (SAMPLES / "documents" / "halcyon-annual-report-2025.pdf").read_bytes()
    progress: list[str] = []

    async def report(current: int, total: int, message: str) -> None:
        progress.append(message)

    doc = await parser.aparse(data, "r.pdf", ParseContext(gateway=gateway, progress=report))
    assert len(gateway.calls) == 1
    content = gateway.calls[0][0]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert doc.meta["vlm_pages"] == [4]  # the chart is the most visual page
    vlm = [e for e in doc.elements if e.source is ElementSource.VLM]
    assert {e.page for e in vlm} == {4}
    assert contains_evidence(doc.canonical_text, "Q3 331.2")
    assert {1, 2, 3} <= {e.page for e in doc.elements}  # other pages via pdfplumber
    assert progress[-1] == "Done"
