"""Word geometry: order-independent alignment of parsed text to the page's words."""

from __future__ import annotations

import asyncio
import io
from typing import Any

import httpx

from app.core.builder import DocumentBuilder
from app.core.documents import ElementType, ParsedDocument
from app.core.geometry import (
    PageWords,
    Word,
    align_document,
    align_page,
    extract_words,
    normalize_token,
)
from app.settings import Settings
from scripts.generate_samples import generate

LEFT = ["Alpha bravo charlie delta", "echo foxtrot golf hotel", "india juliet kilo lima"]
RIGHT = ["mike november oscar papa", "quebec romeo sierra tango", "uniform victor whiskey xray"]


def two_column_pdf() -> bytes:
    """Two columns whose text is stored line by line ACROSS the page (left 1, right 1, …).

    That is how many layout tools write PDFs, and why content-stream parsers such as pypdf
    fuse the columns into single lines.
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4)
    for row, (left, right) in enumerate(zip(LEFT, RIGHT, strict=True)):
        y = 780 - row * 16
        canvas.drawString(60, y, left)
        canvas.drawString(320, y, right)
    canvas.save()
    return buffer.getvalue()


def one_page(text: str) -> ParsedDocument:
    b = DocumentBuilder("parser.test", "t.pdf")
    b.page(1, 595, 842)
    b.add(ElementType.PARAGRAPH, text)
    return b.build()


def word(text: str, x0: float, y0: float, width: float = 30, height: float = 10) -> Word:
    return Word(text=text, x0=x0, y0=y0, x1=x0 + width, y1=y0 + height)


def placed_x(doc: ParsedDocument, page: PageWords) -> dict[str, float]:
    geometry = align_document(doc, [page]).pages[0]
    assert geometry.placed == geometry.tokens, geometry.unplaced
    return {doc.canonical_text[w.start : w.end]: w.x0 for w in geometry.words}


def test_fused_two_column_lines_map_to_both_columns() -> None:
    (page,) = extract_words(two_column_pdf())
    column_order = one_page("\n".join(LEFT + RIGHT))
    fused = one_page("\n".join(f"{a} {b}" for a, b in zip(LEFT, RIGHT, strict=True)))
    for doc in (column_order, fused):
        xs = placed_x(doc, page)
        assert all(xs[w] < 300 for line in LEFT for w in line.split()), xs
        assert all(xs[w] > 300 for line in RIGHT for w in line.split()), xs


def test_repeated_tokens_are_resolved_by_their_neighbours() -> None:
    page = PageWords(
        page=1,
        width=595,
        height=842,
        words=[
            word("Revenue", 50, 100), word("2025", 90, 100),
            word("Margin", 50, 400), word("2025", 90, 400),
        ],
    )  # fmt: skip
    doc = one_page("Margin 2025")
    (_, year) = align_document(doc, [page]).pages[0].words
    assert year.y0 == 400 and year.confidence == "high"


def test_scrambled_order_is_still_placed() -> None:
    page = PageWords(
        page=1, width=595, height=842,
        words=[word(t, 50 + 60 * i, 300) for i, t in enumerate(["Cloud", "412.6", "18.4%"])],
    )  # fmt: skip
    xs = placed_x(one_page("18.4% Cloud 412.6"), page)
    assert xs == {"Cloud": 50, "412.6": 110, "18.4%": 170}


def test_fused_cells_get_a_slice_or_a_union_of_boxes() -> None:
    page = PageWords(
        page=1,
        width=595,
        height=842,
        words=[word("1987-04-12Denver", 50, 200, width=160), word("6.1%", 300, 200),
               word("5.4%", 340, 200)],
    )  # fmt: skip
    geometry = align_document(one_page("1987-04-12 Denver 5.4%6.1%"), [page]).pages[0]
    date, city, fused = geometry.words
    assert date.x0 == 50 and date.x1 <= city.x0 < 210 and city.x1 == 210  # adjacent slices
    assert (fused.x0, fused.x1) == (300, 370) and fused.confidence == "low"


def test_unplaced_text_and_missing_words_are_reported() -> None:
    page = PageWords(
        page=1,
        width=595,
        height=842,
        words=[word("Kept", 50, 100), word("Dropped", 90, 100), word("-", 130, 100)],
    )
    text = "Kept invented"
    placed, unplaced, missing, tokens = align_page(text, 0, len(text), page)
    assert tokens == 2 and len(placed) == 1
    assert [text[s:e] for s, e in unplaced] == ["invented"]
    assert [w.text for w in missing] == ["Dropped"]  # punctuation-only words don't count


def test_normalize_token_keeps_numbers_comparable() -> None:
    assert normalize_token("$1,284.6") == "1284.6" == normalize_token("1,284.6")
    assert normalize_token("(18.4%).") == "18.4%" and normalize_token("|") == ""


def test_pypdf_text_of_the_finance_report_is_fully_placed(settings: Settings) -> None:
    from app.components.parsers.pypdf_text import PypdfParser

    generate(settings.samples_dir)
    data = (settings.samples_dir / "documents" / "halcyon-annual-report-2025.pdf").read_bytes()
    doc = PypdfParser(PypdfParser.parse_params(), settings).parse(data, "report.pdf")
    geometry = align_document(doc, extract_words(data))
    placed = sum(p.placed for p in geometry.pages)
    tokens = sum(p.tokens for p in geometry.pages)
    assert placed / tokens > 0.99
    table_page = next(p for p in geometry.pages if p.page == 3)
    cloud = [w for w in table_page.words if doc.canonical_text[w.start : w.end] == "412.6"]
    assert cloud and cloud[0].y0 > 100  # placed in the table, wherever pypdf put it in the text


async def test_geometry_endpoint(client: httpx.AsyncClient, settings: Settings) -> None:
    generate(settings.samples_dir)
    doc_id = (await client.post("/api/samples/finance/import")).json()["id"]
    run: dict[str, Any] = (
        await client.post(
            "/api/runs",
            json={"kind": "parse", "params": {"document_id": doc_id,
                                              "parser": {"id": "parser.pypdf"}}},
        )
    ).json()  # fmt: skip
    for _ in range(100):
        info = (await client.get(f"/api/runs/{run['id']}")).json()
        if info["status"] in ("completed", "failed"):
            break
        await asyncio.sleep(0.05)
    key = info["result"]["key"]
    page = (await client.get(f"/api/documents/{doc_id}/geometry/{key}", params={"page": 3})).json()
    assert page["text_layer"] and page["placed"] == page["tokens"] > 50
    assert {"x0", "y0", "start", "confidence"} <= set(page["words"][0])
    again = await client.get(f"/api/documents/{doc_id}/geometry/{key}", params={"page": 3})
    assert again.json() == page  # cached
    assert (await client.get(f"/api/documents/{doc_id}/geometry/nope")).status_code == 404
    bad_page = await client.get(f"/api/documents/{doc_id}/geometry/{key}", params={"page": 9})
    assert bad_page.status_code == 400
