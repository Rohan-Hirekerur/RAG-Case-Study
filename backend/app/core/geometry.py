"""Word-level page geometry for any parser: where on the page each piece of parsed text came from.

Only some parsers report element boxes (pdfplumber, Docling, OCR). This module makes every
PDF parser placeable, and at word rather than element precision:

1. **Extract** every word on each text-layer page with its box, once per file and independent
   of the parser (pdfplumber, cached by the file hash).
2. **Align** a parser's canonical text to those words. Parsers emit text in their own order:
   pypdf follows the PDF's content stream, which can fuse the two columns of a page into one
   line or read a table column by column. So alignment must not assume both sides share an
   order. For each page, every canonical token is matched to one of the words with the same
   normalised text, choosing the sequence of boxes that reads most plausibly: a Viterbi pass
   whose transition cost is small for the next word on a line or the start of the next line,
   and grows with the distance jumped. Distinctive tokens have one candidate and anchor the
   path; repeated tokens ("2025", "the", "9.7%") are resolved by their neighbours.
3. **Report** what could not be placed (parsed text with no matching word on its page, such as
   OCR text on a scanned page or wording a vision model rewrote) and what the parser missed
   (words on the page that no token claimed).

A fused two-column line therefore maps to two strips, one in each column, which is both the
accurate answer and the visible symptom of reading-order damage.
"""

from __future__ import annotations

import io
import math
import re
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from app.core.documents import ParsedDocument

GEOMETRY_VERSION = "1"

#: Cost of leaving a token unplaced. It must exceed two long jumps (out to a word and back,
#: about 4.5 each across a whole page): a scrambled table's cells sit far from their reading
#: neighbours, and they should still be placed (with low confidence), not skipped.
UNPLACED_COST = 9.0
#: Transition costs at or below this read naturally (next word, next line), so the match is
#: trusted even when the token is ambiguous.
NATURAL_STEP = 0.6

_TOKEN = re.compile(r"\S+")
_KEEP = re.compile(r"[^0-9a-z%.]+")


class Word(BaseModel):
    text: str
    x0: float
    y0: float
    x1: float
    y1: float


class PageWords(BaseModel):
    page: int
    width: float
    height: float
    words: list[Word]


class PlacedWord(BaseModel):
    """One parsed token placed on the page."""

    x0: float
    y0: float
    x1: float
    y1: float
    start: int = Field(description="Token start in canonical_text")
    end: int
    confidence: Literal["high", "low"]


class PageGeometry(BaseModel):
    page: int
    width: float
    height: float
    text_layer: bool = Field(description="The page has extractable words to align to")
    words: list[PlacedWord] = Field(description="Parsed tokens in canonical-text order")
    unplaced: list[tuple[int, int]] = Field(
        default_factory=list, description="Canonical spans on this page that match no word"
    )
    missing: list[Word] = Field(
        default_factory=list, description="Words on the page that the parsed text never uses"
    )
    tokens: int = 0
    placed: int = 0


class DocumentGeometry(BaseModel):
    version: str = GEOMETRY_VERSION
    pages: list[PageGeometry]


def normalize_token(text: str) -> str:
    """Lower case, digits, letters, '%' and decimal points: "$1,284.6" → "1284.6"."""
    return _KEEP.sub("", text.lower()).strip(".")


def extract_words(data: bytes) -> list[PageWords]:
    """Every word on every page, with its box in PDF points (origin top-left)."""
    import pdfplumber

    pages: list[PageWords] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            width, height = float(page.width), float(page.height)
            words = []
            for w in page.extract_words(keep_blank_chars=False, use_text_flow=False):
                x0, x1 = float(w["x0"]), float(w["x1"])
                y0, y1 = float(w["top"]), float(w["bottom"])
                if x1 < 0 or x0 > width or y1 < 0 or y0 > height:
                    continue  # off-page text has nowhere to be drawn
                words.append(Word(text=w["text"], x0=x0, y0=y0, x1=x1, y1=y1))
            pages.append(PageWords(page=number, width=width, height=height, words=words))
    return pages


def _tokens(text: str, start: int, end: int) -> list[tuple[int, int, str]]:
    out = []
    for m in _TOKEN.finditer(text, start, end):
        norm = normalize_token(m.group(0))
        if norm:
            out.append((m.start(), m.end(), norm))
    return out


def _step_costs(prev: np.ndarray, cur: np.ndarray) -> np.ndarray:
    """Cost of reading from each previous box to each current box (rows: prev, cols: cur).

    Boxes are arrays of (x0, y0, x1, y1). The next word on the same line, or the start of a
    line just below, costs little; anything else costs the log of the distance jumped, in
    units of line height, so a nearby instance of a repeated word beats a distant one.
    """
    px1, py0, py1 = prev[:, 2:3], prev[:, 1:2], prev[:, 3:4]
    cx0, cy0, cy1 = cur[None, :, 0], cur[None, :, 1], cur[None, :, 3]
    h = np.maximum(np.maximum(py1 - py0, cy1 - cy0), 1.0)
    pmid, cmid = (py0 + py1) / 2, (cy0 + cy1) / 2
    gap = cx0 - px1
    dy = cmid - pmid
    same_line = np.abs(dy) < 0.6 * h
    next_word = same_line & (gap > -0.5 * h) & (gap < 2.5 * h)
    wrap = (dy > 0.6 * h) & (dy < 3.2 * h) & (cx0 < px1)
    distance = np.hypot(gap, dy) / h
    cost = np.log1p(distance)
    cost = np.where(wrap, 0.5, cost)
    return np.where(next_word, 0.1, cost)


def align_page(
    text: str, start: int, end: int, page: PageWords
) -> tuple[list[PlacedWord], list[tuple[int, int]], list[Word], int]:
    """Place the canonical tokens in [start, end) on the page's words."""
    tokens = _tokens(text, start, end)
    if not tokens or not page.words:
        spans = [(s, e) for s, e, _ in tokens]
        return [], _merge_runs(spans, text), list(page.words), len(tokens)
    boxes = np.array([[w.x0, w.y0, w.x1, w.y1] for w in page.words], dtype=float)
    by_text: dict[str, list[int]] = {}
    for i, w in enumerate(page.words):
        norm = normalize_token(w.text)
        if norm:
            by_text.setdefault(norm, []).append(i)

    # Viterbi over states = candidate word indexes, plus -1 for "unplaced". An unplaced state
    # remembers the box of the path that led to it, so distances stay meaningful across gaps.
    nan_box = np.full(4, np.nan)
    states: list[int] = []
    costs = np.zeros(0)
    pos = np.zeros((0, 4))
    backs: list[np.ndarray] = []
    state_lists: list[list[int]] = []
    step_cost: list[np.ndarray] = []
    for index, (_, _, norm) in enumerate(tokens):
        candidates = by_text.get(norm, [])
        new_states = [*candidates, -1]
        if index == 0:
            new_costs = np.array([0.0] * len(candidates) + [UNPLACED_COST])
            back = np.full(len(new_states), -1)
            new_pos = (
                np.vstack([boxes[candidates], nan_box[None, :]])
                if candidates
                else (nan_box[None, :])
            )
            into = np.zeros(len(new_states))
        else:
            known = ~np.isnan(pos[:, 0])
            if candidates:
                trans = np.zeros((len(states), len(candidates)))
                if known.any():
                    trans[known] = _step_costs(pos[known], boxes[candidates])
                total = costs[:, None] + trans
                best_prev = np.argmin(total, axis=0)
                cand_costs = total[best_prev, np.arange(len(candidates))]
                cand_into = trans[best_prev, np.arange(len(candidates))]
            else:
                best_prev = np.zeros(0, dtype=int)
                cand_costs = np.zeros(0)
                cand_into = np.zeros(0)
            none_prev = int(np.argmin(costs))
            new_costs = np.concatenate([cand_costs, [costs[none_prev] + UNPLACED_COST]])
            back = np.concatenate([best_prev, [none_prev]])
            none_pos = pos[none_prev][None, :]
            new_pos = np.vstack([boxes[candidates], none_pos]) if candidates else none_pos
            into = np.concatenate([cand_into, [0.0]])
        states, costs, pos = new_states, new_costs, new_pos
        backs.append(back)
        state_lists.append(states)
        step_cost.append(into)

    # Walk back the cheapest path.
    chosen: list[int] = [0] * len(tokens)
    entry: list[float] = [0.0] * len(tokens)
    s = int(np.argmin(costs))
    for index in range(len(tokens) - 1, -1, -1):
        chosen[index] = state_lists[index][s]
        entry[index] = float(step_cost[index][s])
        s = int(backs[index][s])

    # Resolve double claims: a later token whose word is taken moves to the nearest unclaimed
    # word with the same text (two "Segment" tokens and two "Segment" words on a page).
    claims: dict[int, int] = {}
    for index, word in enumerate(chosen):
        if word < 0:
            continue
        if word in claims:
            free = [w for w in by_text.get(tokens[index][2], []) if w not in claims]
            if free:
                ref = boxes[word]
                word = min(free, key=lambda w: float(np.hypot(*(boxes[w][:2] - ref[:2]))))
                chosen[index] = word
                entry[index] = math.inf  # moved: not a natural reading step
            else:
                chosen[index] = -1
                continue
        claims[word] = index

    placed: list[PlacedWord] = []
    unplaced: list[tuple[int, int]] = []
    claimed: set[int] = set(claims)
    for index, (t_start, t_end, norm) in enumerate(tokens):
        word = chosen[index]
        if word < 0:
            box = _partial_match(norm, index, tokens, chosen, page.words, boxes, claimed)
            if box is None:
                unplaced.append((t_start, t_end))
            else:
                placed.append(PlacedWord(**box, start=t_start, end=t_end, confidence="low"))
            continue
        nxt = entry[index + 1] if index + 1 < len(tokens) and chosen[index + 1] >= 0 else math.inf
        unique = len(by_text.get(norm, [])) == 1
        natural = entry[index] <= NATURAL_STEP or nxt <= NATURAL_STEP
        w = page.words[word]
        placed.append(
            PlacedWord(
                x0=w.x0,
                y0=w.y0,
                x1=w.x1,
                y1=w.y1,
                start=t_start,
                end=t_end,
                confidence="high" if unique or natural else "low",
            )
        )
    missing = [w for i, w in enumerate(page.words) if i not in claimed and normalize_token(w.text)]
    return placed, _merge_runs(unplaced, text), missing, len(tokens)


def _partial_match(
    norm: str,
    index: int,
    tokens: list[tuple[int, int, str]],
    chosen: list[int],
    words: list[Word],
    boxes: np.ndarray,
    claimed: set[int],
) -> dict[str, float] | None:
    """Place a token that matches no whole word: part of a word, or several words joined.

    Word extraction and parsers disagree on where words end in tight tables: pdfplumber can
    fuse neighbouring cells ("1987-04-12Denver"), pypdf can fuse them the other way
    ("5.4%6.1%"). A token inside a longer word gets the matching slice of its box; a token
    equal to consecutive words joined gets their union. The nearest option to the previous
    placed token wins, and the result is always low confidence.
    """
    if len(norm) < 2:
        return None
    ref = next((boxes[chosen[j]] for j in range(index - 1, -1, -1) if chosen[j] >= 0), None)
    options: list[tuple[float, dict[str, float], list[int]]] = []
    norms = [normalize_token(w.text) for w in words]
    for i, word_norm in enumerate(norms):
        at = word_norm.find(norm)
        if at >= 0 and len(word_norm) > len(norm):
            w = words[i]
            width = w.x1 - w.x0
            x0 = w.x0 + width * at / len(word_norm)
            x1 = w.x0 + width * (at + len(norm)) / len(word_norm)
            options.append((_distance(ref, boxes[i]), {"x0": x0, "y0": w.y0, "x1": x1,
                                                      "y1": w.y1}, [i]))  # fmt: skip
        for span in (2, 3):
            joined = norms[i : i + span]
            # Pairs are tried both ways round: a scrambled table can fuse cells in reverse.
            if i + span <= len(norms) and (
                "".join(joined) == norm or (span == 2 and "".join(joined[::-1]) == norm)
            ):
                group = words[i : i + span]
                box = {
                    "x0": min(g.x0 for g in group),
                    "y0": min(g.y0 for g in group),
                    "x1": max(g.x1 for g in group),
                    "y1": max(g.y1 for g in group),
                }
                options.append((_distance(ref, boxes[i]), box, list(range(i, i + span))))
    if not options:
        return None
    _, box, used = min(options, key=lambda o: o[0])
    claimed.update(used)
    return box


def _distance(ref: np.ndarray | None, box: np.ndarray) -> float:
    return 0.0 if ref is None else float(np.hypot(*(box[:2] - ref[:2])))


def _merge_runs(spans: list[tuple[int, int]], text: str) -> list[tuple[int, int]]:
    """Join neighbouring spans separated only by whitespace."""
    runs: list[tuple[int, int]] = []
    for s, e in spans:
        if runs and not text[runs[-1][1] : s].strip():
            runs[-1] = (runs[-1][0], e)
        else:
            runs.append((s, e))
    return runs


def align_document(doc: ParsedDocument, pages: list[PageWords]) -> DocumentGeometry:
    """Place each page's parsed text on that page's words."""
    by_number = {p.page: p for p in pages}
    result = []
    for page in doc.pages:
        words = by_number.get(page.number)
        if words is None:
            continue
        placed, unplaced, missing, tokens = align_page(
            doc.canonical_text, page.start, page.end, words
        )
        result.append(
            PageGeometry(
                page=page.number,
                width=words.width,
                height=words.height,
                text_layer=bool(words.words),
                words=placed,
                unplaced=unplaced,
                missing=missing,
                tokens=tokens,
                placed=len(placed),
            )
        )
    return DocumentGeometry(pages=result)
