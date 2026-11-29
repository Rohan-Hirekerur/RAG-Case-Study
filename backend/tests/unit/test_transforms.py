"""Transforms, the cached parse chain, and Office/HTML upload checks."""

from __future__ import annotations

import io
import zipfile
from typing import Any

import pytest

from app.components.transforms.figures import FigureTransform
from app.components.transforms.header_footer import HeaderFooterTransform, line_key
from app.components.transforms.table_format import TableFormatTransform
from app.core.builder import DocumentBuilder
from app.core.config import InvalidConfigError, PipelineConfig, Slot, normalize_config
from app.core.documents import BBox, ElementType, ParsedDocument
from app.core.tables import TableData
from app.pipelines.parsing import UnsupportedFormatError, check_format, parse_document
from app.registry import registry
from app.services.documents import InvalidUploadError, inspect_upload
from app.services.workspaces import WorkspaceService
from app.settings import Settings
from app.storage.db import Database
from tests.unit.test_pipelines import FakeDeps, Recorder, _import_finance, deps  # noqa: F401


def _report() -> ParsedDocument:
    builder = DocumentBuilder("parser.test", "r.pdf")
    for page, topic in ((1, "apples"), (2, "bananas"), (3, "cherries")):
        builder.page(page, 600, 800)
        builder.add(ElementType.PARAGRAPH, f"Acme Annual Report\nThis page is about {topic}.")
        if page == 2:
            builder.add(
                ElementType.TABLE,
                "flat",
                table=TableData(rows=[["Item", "Value"], ["Revenue", "10"]], header_rows=1),
            )
            builder.add(ElementType.FIGURE, "[Figure]", bbox=BBox(x0=50, y0=50, x1=300, y1=300))
        builder.add(ElementType.FOOTER, f"Page {page}")
    return builder.build()


def _make(cls: Any, settings: Settings, **params: Any) -> Any:
    return cls(cls.parse_params(params), settings)


def test_table_format_rerenders_grids(settings: Settings) -> None:
    doc = _make(TableFormatTransform, settings, format="row_sentences").transform(_report(), b"")
    table = next(e for e in doc.elements if e.type is ElementType.TABLE)
    assert table.text == "Item: Revenue; Value: 10."
    assert doc.canonical_text[table.start : table.end] == table.text
    assert doc.meta["table_format"] == {"format": "row_sentences", "tables": 1}


def test_header_footer_removes_typed_and_repeating_lines(settings: Settings) -> None:
    assert line_key("Page 12 of 40") == line_key("Page 3 of 40")
    doc = _make(HeaderFooterTransform, settings).transform(_report(), b"")
    assert "Acme Annual Report" not in doc.canonical_text
    assert "Page 2" not in doc.canonical_text
    assert "This page is about bananas." in doc.canonical_text
    assert doc.meta["header_footer"]["removed"] == 6

    typed_only = _make(HeaderFooterTransform, settings, remove_repeating=False)
    kept = typed_only.transform(_report(), b"")
    assert "Acme Annual Report" in kept.canonical_text and "Page 1" not in kept.canonical_text


def test_figures_drop_and_keep(settings: Settings) -> None:
    report = _report()
    assert _make(FigureTransform, settings).transform(report, b"") is report
    dropped = _make(FigureTransform, settings, mode="drop").transform(report, b"")
    assert "[Figure]" not in dropped.canonical_text
    assert dropped.meta["figures"] == {"mode": "drop", "dropped": 1}


def test_transforms_are_normalized_and_checked() -> None:
    registry.discover()
    config = PipelineConfig.model_validate(
        {"ingest": {"transforms": [{"id": "transform.table_format"}]}}
    )
    normalized = normalize_config(config, registry)
    assert normalized.ingest.transforms == [
        Slot(id="transform.table_format", params={"format": "markdown"})
    ]
    bad = PipelineConfig.model_validate({"ingest": {"transforms": [{"id": "parser.pypdf"}]}})
    with pytest.raises(InvalidConfigError):
        normalize_config(bad, registry)


async def _finance(deps: FakeDeps, db: Database) -> str:  # noqa: F811
    await WorkspaceService(db).ensure_default()
    return await _import_finance(deps)


async def test_parse_chain_caches_each_step(deps: FakeDeps, db: Database) -> None:  # noqa: F811
    doc_id = await _finance(deps, db)
    document = await deps.documents.get(doc_id)
    parser = Slot(id="parser.pdfplumber", params={})
    transforms = [Slot(id="transform.header_footer"), Slot(id="transform.table_format")]
    config = normalize_config(
        PipelineConfig.model_validate(
            {
                "ingest": {
                    "parser": parser.model_dump(),
                    "transforms": [t.model_dump() for t in transforms],
                }
            }
        ),
        registry,
    )
    kwargs: dict[str, Any] = {
        "document_id": doc_id,
        "filename": document.filename,
        "sha256": document.sha256,
        "parser_slot": config.ingest.parser,
        "transforms": config.ingest.transforms,
    }
    first = await parse_document(deps, **kwargs)
    assert [s["cached"] for s in first.steps] == [False, False, False]
    assert "Synthetic document generated" not in first.document.canonical_text
    assert [s["id"] for s in first.document.meta["steps"]] == [
        "parser.pdfplumber",
        "transform.header_footer",
        "transform.table_format",
    ]
    again = await parse_document(deps, **kwargs)
    assert again.cached and again.key == first.key

    # Changing only the last transform reuses the parse and the first transform.
    kwargs["transforms"] = [
        config.ingest.transforms[0],
        Slot(id="transform.table_format", params={"format": "html"}),
    ]
    changed = await parse_document(deps, **kwargs)
    assert [s["cached"] for s in changed.steps] == [True, True, False]
    assert "<table>" in changed.document.canonical_text


def test_parser_format_is_checked(settings: Settings) -> None:
    from app.components.parsers.markitdown_convert import MarkItDownParser
    from app.components.parsers.pypdf_text import PypdfParser

    docx = _zip({"word/document.xml": b"<w/>"})
    with pytest.raises(UnsupportedFormatError, match=r"cannot read \.docx"):
        check_format(_make(PypdfParser, settings), "report.docx", docx)
    check_format(_make(MarkItDownParser, settings), "report.docx", docx)
    check_format(_make(PypdfParser, settings), "misnamed.docx", b"%PDF-1.7 ...")  # content wins


def _zip(parts: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def test_inspect_upload_identifies_formats_by_content() -> None:
    docx = _zip({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<w/>"})
    assert inspect_upload(docx, "a.docx", 10).format == "docx"
    pptx = _zip(
        {
            "ppt/presentation.xml": b"<p/>",
            "ppt/slides/slide1.xml": b"",
            "ppt/slides/slide2.xml": b"",
        }
    )
    check = inspect_upload(pptx, "deck.pptx", 10)
    assert (check.format, check.pages) == ("pptx", 2)
    html = b"<!DOCTYPE html><html><body><h1>Hi</h1></body></html>"
    assert inspect_upload(html, "page.html", 10).content_type == "text/html"

    with pytest.raises(InvalidUploadError, match="macros"):
        inspect_upload(_zip({"word/document.xml": b"", "word/vbaProject.bin": b""}), "m.docm", 10)
    with pytest.raises(InvalidUploadError):
        inspect_upload(html, "page.txt", 10)  # HTML is only accepted with an HTML name
    with pytest.raises(InvalidUploadError):
        inspect_upload(_zip({"random.txt": b"x"}), "x.zip", 10)
