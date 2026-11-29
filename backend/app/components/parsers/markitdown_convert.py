"""MarkItDown (Microsoft, MIT): converts Office files, HTML and PDFs to Markdown."""

from __future__ import annotations

import io
from pathlib import PurePath
from typing import ClassVar

from app.components.base import Parser
from app.components.parsers.markdown_blocks import markdown_blocks
from app.core.builder import DocumentBuilder
from app.core.documents import ParsedDocument
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


@register_component
class MarkItDownParser(Parser):
    formats: ClassVar[frozenset[str]] = frozenset({"pdf", "docx", "pptx", "xlsx", "html"})
    meta = ComponentMeta(
        id="parser.markitdown",
        stage=Stage.PARSER,
        name="MarkItDown (Office and HTML to Markdown)",
        summary=(
            "Converts Word, PowerPoint, Excel and HTML to Markdown using each format's own "
            "structure (headings, lists, tables, one page per slide). PDFs get plain pdfminer "
            "text."
        ),
        pros=[
            "Office and HTML structure comes for free: real headings and real tables",
            "Fast and light: no models, no rendering",
            "Markdown output is what LLMs read best",
        ],
        cons=[
            "No positions or boxes, so there is nothing to highlight on a page",
            "PDF support is plain text with no table detection",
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
