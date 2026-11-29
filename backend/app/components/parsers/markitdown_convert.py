"""MarkItDown (Microsoft, MIT): converts Office files, HTML and PDFs to Markdown."""

from __future__ import annotations

import io
import threading
import zipfile
from pathlib import PurePath
from typing import Any, BinaryIO, ClassVar

from app.components.base import Parser
from app.components.parsers.markdown_blocks import markdown_blocks
from app.core.builder import DocumentBuilder
from app.core.documents import ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

_PATCH_LOCK = threading.Lock()
_patched = False


def _guard_docx_preprocessing() -> None:
    """Work around a MarkItDown 0.1.9 bug: its DOCX math pre-processing can strip the XML
    namespaces from word/document.xml, after which mammoth reports "Could not find the body
    element". Keep the pre-processed file only if it still has a body; otherwise use the
    original bytes (losing only OMML-to-LaTeX conversion of equations)."""
    global _patched
    with _PATCH_LOCK:
        if _patched:
            return
        from markitdown.converters import _docx_converter

        original = _docx_converter.pre_process_docx

        def safe(stream: BinaryIO) -> Any:
            data = stream.read()
            processed = original(io.BytesIO(data))
            try:
                with zipfile.ZipFile(processed) as archive:
                    intact = b"<w:body" in archive.read("word/document.xml")
            except (KeyError, zipfile.BadZipFile):
                intact = False
            processed.seek(0)
            return processed if intact else io.BytesIO(data)

        _docx_converter.pre_process_docx = safe  # type: ignore[assignment]
        _patched = True


@register_component
class MarkItDownParser(Parser):
    formats: ClassVar[frozenset[str]] = frozenset({"pdf", "docx", "pptx", "xlsx", "html"})
    meta = ComponentMeta(
        id="parser.markitdown",
        stage=Stage.PARSER,
        version="2",  # DOCX pre-processing guard, blank table headers
        name="MarkItDown (Office and HTML to Markdown)",
        summary=(
            "Converts Word, PowerPoint, Excel and HTML to Markdown using each format's own "
            "structure (headings, lists, tables, one page per slide). PDFs go through "
            "pdfplumber with word-aligned table detection, falling back to plain pdfminer text."
        ),
        pros=[
            "Office and HTML structure comes for free: real headings and real tables",
            "Fast and light: no models, no rendering",
            "Markdown output is what LLMs read best",
        ],
        cons=[
            "No positions or boxes, so there is nothing to highlight on a page",
            "PDFs get no headings or element types, and no OCR for scans",
            "Images and charts are dropped unless an LLM captioner is configured",
        ],
        best_for=["Word, PowerPoint, Excel and HTML sources", "Wikis and intranet exports"],
        latency=LatencyClass.FAST,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT",
        phase=2,
        tags=["office", "html", "pdf", "markdown"],
        requires={"python_packages": ["markitdown"]},
    )

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        from markitdown import MarkItDown, StreamInfo

        _guard_docx_preprocessing()

        extension = PurePath(filename).suffix.lower() or ".pdf"
        if data.startswith(b"%PDF"):
            extension = ".pdf"
        result = MarkItDown(enable_plugins=False).convert_stream(
            io.BytesIO(data), stream_info=StreamInfo(extension=extension)
        )
        builder = DocumentBuilder(self.meta.id, filename)
        markdown = result.markdown or ""
        # pdfminer separates PDF pages with form feeds; Office formats mark slides in comments.
        pages = markdown.split("\f") if extension == ".pdf" else [markdown]
        blocks = [b for n, text in enumerate(pages, 1) for b in markdown_blocks(text, page=n)]
        current = 0
        for block in blocks:
            while current < block.page:
                current += 1
                builder.page(current)
            builder.add(block.type, block.text, level=block.level, table=block.table)
        if current == 0:
            builder.page(1)
            builder.warn("MarkItDown produced no text for this file.")
        return builder.build({"format": extension.lstrip(".")})
