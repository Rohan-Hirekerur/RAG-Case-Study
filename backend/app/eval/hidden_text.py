"""Find text in a PDF that a reader can't see but a parser will extract.

Hidden text is how prompt injections and SEO spam get into a RAG index: white text on a white
page, microscopic fonts, or text placed outside the visible page. The scan reads the PDF's
characters with pdfplumber, independently of the parser chosen, so the lab can say whether the
chosen parser passed the hidden text on.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel

HiddenReason = Literal["white_text", "tiny_text", "off_page"]

REASON_LABELS: dict[str, str] = {
    "white_text": "White text (invisible on a white page)",
    "tiny_text": "Text too small to read",
    "off_page": "Text outside the visible page",
}
TINY_POINTS = 2.0
MIN_RUN_CHARS = 8


class HiddenTextFlag(BaseModel):
    page: int
    reason: HiddenReason
    text: str
    chars: int


def _is_white(color: Any) -> bool:
    """pdfplumber colours are gray (g,), RGB (r, g, b) or CMYK (c, m, y, k) tuples in 0..1."""
    if color is None:
        return False
    values = color if isinstance(color, list | tuple) else (color,)
    try:
        numbers = [float(v) for v in values]
    except (TypeError, ValueError):
        return False
    if len(numbers) in (1, 3):
        return all(v >= 0.95 for v in numbers)
    if len(numbers) == 4:
        return all(v <= 0.05 for v in numbers)
    return False


def _reason(char: dict[str, Any], width: float, height: float) -> HiddenReason | None:
    if char.get("x1", 0) < 0 or char.get("x0", 0) > width or char.get("bottom", 0) < 0:
        return "off_page"
    if char.get("top", 0) > height:
        return "off_page"
    if float(char.get("size") or 10) < TINY_POINTS:
        return "tiny_text"
    if _is_white(char.get("non_stroking_color")):
        return "white_text"
    return None


def _runs(chars: Sequence[dict[str, Any]], width: float, height: float) -> list[tuple[str, str]]:
    """Consecutive characters with the same hidden reason, as (reason, text)."""
    runs: list[tuple[str, list[str]]] = []
    previous_top: float | None = None
    for char in chars:
        reason = _reason(char, width, height)
        text = char.get("text", "")
        top = float(char.get("top", 0))
        if previous_top is not None and abs(top - previous_top) > 2:
            text = " " + text  # a new line: wrapped text has no space character
        previous_top = top
        if reason is None:
            if runs and runs[-1][0] != "":
                runs.append(("", []))
            continue
        if runs and runs[-1][0] == reason:
            runs[-1][1].append(text)
        else:
            runs.append((reason, [text]))
    return [(r, "".join(t)) for r, t in runs if r]


def scan_hidden_text(data: bytes) -> list[HiddenTextFlag]:
    if not data.startswith(b"%PDF"):
        return []
    import pdfplumber

    flags: list[HiddenTextFlag] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            # Text lying on a white rectangle on a coloured background is rare in practice;
            # we assume a white page.
            for reason, text in _runs(page.chars, float(page.width), float(page.height)):
                cleaned = " ".join(text.split())
                if len(cleaned) >= MIN_RUN_CHARS:
                    flags.append(
                        HiddenTextFlag(
                            page=number,
                            reason=reason,
                            text=cleaned[:500],
                            chars=len(cleaned),
                        )
                    )
    return flags
