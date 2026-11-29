"""Split Markdown (from MarkItDown or a vision model) into typed elements."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.documents import ElementType
from app.core.tables import TableData, to_markdown

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_LIST = re.compile(r"^\s*(?:[-*+•]|\d{1,3}[.)])\s+")
_IMAGE = re.compile(r"^!\[([^\]]*)\]\([^)]*\)\s*$")
_SEPARATOR = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_SLIDE = re.compile(r"^<!--\s*Slide number:\s*(\d+)\s*-->$", re.IGNORECASE)
_COMMENT = re.compile(r"^<!--.*-->$")
_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!$|>~])")


def unescape(text: str) -> str:
    """Markdown backslash escapes (\\$, \\*) are formatting, not content."""
    return _ESCAPE.sub(r"\1", text)


@dataclass
class MdBlock:
    type: ElementType
    text: str
    level: int | None = None
    table: TableData | None = None
    page: int = 1


def _cells(line: str) -> list[str]:
    inner = line.strip()
    inner = inner[1:] if inner.startswith("|") else inner
    inner = inner[:-1] if inner.endswith("|") else inner
    return [unescape(" ".join(c.split())) for c in re.split(r"(?<!\\)\|", inner)]


def _table(lines: list[str]) -> TableData:
    rows: list[list[str]] = []
    header_rows = 0
    for index, line in enumerate(lines):
        if _SEPARATOR.match(line.strip()):
            header_rows = index if index else 0
            continue
        rows.append(_cells(line))
    # Converters such as mammoth emit a blank header row when the source table has none marked;
    # the first real row is then the header.
    if header_rows == 1 and rows and not any(rows[0]):
        rows = rows[1:]
        header_rows = 1 if len(rows) > 1 else 0
    return TableData(rows=rows, header_rows=header_rows)


def markdown_blocks(markdown: str, page: int = 1) -> list[MdBlock]:
    """Typed blocks in order. ``<!-- Slide number: N -->`` comments (PPTX) start new pages."""
    blocks: list[MdBlock] = []
    paragraph: list[str] = []
    table: list[str] = []
    fence: list[str] | None = None

    def flush() -> None:
        if paragraph:
            text = unescape("\n".join(paragraph).strip())
            kind = ElementType.LIST_ITEM if _LIST.match(paragraph[0]) else ElementType.PARAGRAPH
            blocks.append(MdBlock(kind, text, page=page))
            paragraph.clear()
        if table:
            data = _table(table)
            if data.rows:
                blocks.append(MdBlock(ElementType.TABLE, to_markdown(data), table=data, page=page))
            table.clear()

    for raw in markdown.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if fence is not None:
            if stripped.startswith("```"):
                blocks.append(MdBlock(ElementType.PARAGRAPH, "\n".join(fence), page=page))
                fence = None
            else:
                fence.append(line)
            continue
        if stripped.startswith("```"):
            flush()
            fence = []
            continue
        if slide := _SLIDE.match(stripped):
            flush()
            page = int(slide.group(1))
            continue
        if _COMMENT.match(stripped):
            continue
        if stripped.startswith("|"):
            if paragraph:
                flush()
            table.append(stripped)
            continue
        if table:
            flush()
        if not stripped:
            flush()
            continue
        if heading := _HEADING.match(stripped):
            flush()
            level = len(heading.group(1))
            kind = ElementType.TITLE if level == 1 else ElementType.SECTION_HEADER
            blocks.append(MdBlock(kind, unescape(heading.group(2)), level=level, page=page))
            continue
        if image := _IMAGE.match(stripped):
            flush()
            alt = image.group(1).strip()
            blocks.append(
                MdBlock(ElementType.FIGURE, f"[Figure: {alt}]" if alt else "[Figure]", page=page)
            )
            continue
        if _LIST.match(line) and paragraph:  # each list item is its own element
            flush()
        paragraph.append(stripped)
    if fence:
        blocks.append(MdBlock(ElementType.PARAGRAPH, "\n".join(fence), page=page))
    flush()
    return blocks
