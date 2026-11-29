"""Render PDF pages to images with pypdfium2 (Apache-2.0/BSD), for OCR, vision models and the UI."""

from __future__ import annotations

import io
from collections.abc import Iterator
from typing import Any

POINTS_PER_INCH = 72


def iter_page_images(
    data: bytes, dpi: int, pages: set[int] | None = None
) -> Iterator[tuple[int, Any]]:
    """Yield (page number, PIL image) for each page, or only for ``pages`` (1-based)."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        for index in range(len(pdf)):
            number = index + 1
            if pages is not None and number not in pages:
                continue
            page = pdf[index]
            try:
                bitmap = page.render(scale=dpi / POINTS_PER_INCH)
                yield number, bitmap.to_pil()
            finally:
                page.close()
    finally:
        pdf.close()


def render_page_png(data: bytes, page_number: int, dpi: int = 96) -> bytes:
    for _, image in iter_page_images(data, dpi, {page_number}):
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    raise IndexError(f"Page {page_number} does not exist")


def page_sizes(data: bytes) -> list[tuple[float, float]]:
    """(width, height) of every page in points."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        return [tuple(pdf[i].get_size()) for i in range(len(pdf))]
    finally:
        pdf.close()
