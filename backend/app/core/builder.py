"""Builds a ``ParsedDocument`` from elements, so every parser and transform lays out text alike.

Elements on a page are joined by a blank line and pages are joined by a blank line, so the
canonical text reads naturally and every element's ``start``/``end`` offsets point at its text.
Headings update a section path that later elements inherit (Phase 3 chunkers use it).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.core.documents import BBox, Element, ElementSource, ElementType, Page, ParsedDocument
from app.core.tables import TableData

ELEMENT_SEPARATOR = "\n\n"
PAGE_SEPARATOR = "\n\n"
MIN_TEXT_CHARS = 20

_HEADINGS = {ElementType.TITLE, ElementType.SECTION_HEADER}
_RUNNING = {ElementType.HEADER, ElementType.FOOTER}


class _PendingPage:
    def __init__(self, number: int, width: float | None, height: float | None) -> None:
        self.number = number
        self.width = width
        self.height = height
        self.has_text_layer: bool | None = None
        self.elements: list[Element] = []


class DocumentBuilder:
    def __init__(self, parser_id: str, filename: str) -> None:
        self.parser_id = parser_id
        self.filename = filename
        self.warnings: list[str] = []
        self._pages: list[_PendingPage] = []
        self._sections: list[tuple[int, str]] = []

    def page(
        self,
        number: int,
        width: float | None = None,
        height: float | None = None,
        has_text_layer: bool | None = None,
    ) -> None:
        """Start a page. ``has_text_layer`` defaults to whether the page ends up with text."""
        pending = _PendingPage(number, width, height)
        pending.has_text_layer = has_text_layer
        self._pages.append(pending)

    def add(
        self,
        type: ElementType,
        text: str,
        *,
        bbox: BBox | None = None,
        source: ElementSource = ElementSource.TEXT_LAYER,
        level: int | None = None,
        table: TableData | None = None,
        confidence: float | None = None,
    ) -> None:
        text = text.strip("\n")
        if not text.strip():
            return
        if not self._pages:
            self.page(1)
        if type in _HEADINGS:
            depth = level or (1 if type is ElementType.TITLE else 2)
            self._sections = [s for s in self._sections if s[0] < depth]
            self._sections.append((depth, " ".join(text.split())))
            path = [s[1] for s in self._sections]
        else:
            path = [s[1] for s in self._sections]
        self._pages[-1].elements.append(
            Element(
                type=type,
                text=text,
                page=self._pages[-1].number,
                start=0,
                end=0,
                bbox=bbox,
                section_path=[] if type in _RUNNING else path,
                source=source,
                level=level,
                table=table,
                confidence=confidence,
            )
        )

    def add_element(self, element: Element) -> None:
        """Re-add an existing element (used by transforms); offsets and page are recomputed."""
        self.add(
            element.type,
            element.text,
            bbox=element.bbox,
            source=element.source,
            level=element.level,
            table=element.table,
            confidence=element.confidence,
        )

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def build(self, meta: dict[str, Any] | None = None) -> ParsedDocument:
        parts: list[str] = []
        pages: list[Page] = []
        elements: list[Element] = []
        offset = 0
        for index, pending in enumerate(self._pages):
            if index:
                parts.append(PAGE_SEPARATOR)
                offset += len(PAGE_SEPARATOR)
            page_start = offset
            for position, element in enumerate(pending.elements):
                if position:
                    parts.append(ELEMENT_SEPARATOR)
                    offset += len(ELEMENT_SEPARATOR)
                element.start, element.end = offset, offset + len(element.text)
                parts.append(element.text)
                offset = element.end
                elements.append(element)
            chars = offset - page_start
            text_layer = any(e.source is ElementSource.TEXT_LAYER for e in pending.elements)
            has_text = (
                pending.has_text_layer
                if pending.has_text_layer is not None
                else text_layer and chars >= MIN_TEXT_CHARS
            )
            pages.append(
                Page(
                    number=pending.number,
                    width=pending.width,
                    height=pending.height,
                    start=page_start,
                    end=offset,
                    char_count=chars,
                    has_text_layer=has_text,
                )
            )
        return ParsedDocument(
            parser_id=self.parser_id,
            filename=self.filename,
            pages=pages,
            elements=elements,
            canonical_text="".join(parts),
            warnings=list(self.warnings),
            meta=dict(meta or {}),
        )


def rebuild(
    doc: ParsedDocument, elements: Iterable[Element], *, warnings: Iterable[str] = ()
) -> ParsedDocument:
    """A copy of ``doc`` with new elements (same pages), re-laid out into canonical text.

    Transforms use this after changing, adding or dropping elements.
    """
    builder = DocumentBuilder(doc.parser_id, doc.filename)
    builder.warnings = [*doc.warnings, *warnings]
    by_page: dict[int, list[Element]] = {}
    for element in elements:
        by_page.setdefault(element.page, []).append(element)
    for page in doc.pages:
        builder.page(page.number, page.width, page.height, page.has_text_layer)
        for element in by_page.get(page.number, []):
            builder.add_element(element)
    return builder.build(doc.meta)
