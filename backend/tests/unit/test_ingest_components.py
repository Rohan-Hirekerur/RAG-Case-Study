"""Parser, chunker and embedder invariants (no network, no model downloads)."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from app.components.base import Embedder, EmbeddingInfo
from app.components.chunkers.recursive import RecursiveChunker
from app.components.embedders.fastembed_local import BGE_QUERY_PREFIX, FastEmbedEmbedder
from app.components.parsers.pypdf_text import PypdfParser
from app.core.documents import Page, ParsedDocument
from app.llm.cache import EmbeddingCache, SqliteCache
from app.settings import Settings


def _pdf(pages: list[list[str]]) -> bytes:
    """A small PDF; an empty list of lines makes a page with no text layer."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=A4)
    for lines in pages:
        y = 800
        for line in lines:
            canvas.drawString(72, y, line)
            y -= 14
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def test_pypdf_spans_map_back_to_pages(settings: Settings) -> None:
    data = _pdf(
        [["Revenue grew strongly.", "", "Margins improved."], [], ["Final page text here."]]
    )
    doc = PypdfParser(PypdfParser.parse_params(), settings).parse(data, "x.pdf")

    assert [p.number for p in doc.pages] == [1, 2, 3]
    for page in doc.pages:
        assert doc.canonical_text[page.start : page.end].strip() or not page.has_text_layer
    assert "Revenue grew strongly." in doc.canonical_text
    assert not doc.pages[1].has_text_layer
    assert any("Page 2" in w for w in doc.warnings)
    for element in doc.elements:
        assert doc.canonical_text[element.start : element.end] == element.text
        page = doc.pages[element.page - 1]
        assert page.start <= element.start <= element.end <= page.end


def test_pypdf_rejects_unknown_params() -> None:
    with pytest.raises(ValidationError):
        PypdfParser.parse_params({"extraction_mode": "magic"})


def _doc(text: str, page_breaks: list[int]) -> ParsedDocument:
    bounds = [0, *page_breaks, len(text)]
    pages = [
        Page(number=i + 1, start=bounds[i], end=bounds[i + 1], char_count=bounds[i + 1] - bounds[i])
        for i in range(len(bounds) - 1)
    ]
    return ParsedDocument(
        parser_id="parser.test", filename="t", pages=pages, elements=[], canonical_text=text
    )


def test_recursive_chunks_are_exact_spans_within_size(settings: Settings) -> None:
    paragraphs = [f"Paragraph {i}. " + "word " * (20 + i * 7) for i in range(12)]
    text = "\n\n".join(p.strip() for p in paragraphs)
    doc = _doc(text, [len(text) // 2])
    chunker = RecursiveChunker(
        RecursiveChunker.parse_params({"chunk_size": 300, "chunk_overlap": 50}), settings
    )
    chunks = chunker.chunk(doc)

    assert len(chunks) > 3
    assert [c.index for c in chunks] == list(range(len(chunks)))
    assert len({c.id for c in chunks}) == len(chunks)
    for chunk in chunks:
        assert len(chunk.text) <= 300
        assert text[chunk.start : chunk.end] == chunk.text
        assert chunk.embed_text == chunk.text
        assert chunk.pages and set(chunk.pages) <= {1, 2}
    assert chunks[0].pages == [1]
    assert chunks[-1].pages == [2]


def test_recursive_overlap_must_be_smaller_than_size() -> None:
    with pytest.raises(ValidationError, match="chunk_overlap"):
        RecursiveChunker.parse_params({"chunk_size": 200, "chunk_overlap": 200})


def test_pages_for_span_handles_boundaries() -> None:
    doc = _doc("a" * 100, [40, 70])
    assert doc.pages_for_span(0, 40) == [1]
    assert doc.pages_for_span(39, 41) == [1, 2]
    assert doc.pages_for_span(70, 100) == [3]


class CountingEmbedder(Embedder):
    """Deterministic fake: vector = [len(text), number of 'a's, 1]."""

    meta = FastEmbedEmbedder.meta
    calls: list[list[str]]

    def __init__(self, settings: Settings) -> None:
        super().__init__(FastEmbedEmbedder.parse_params(), settings)
        self.calls = []

    def info(self) -> EmbeddingInfo:
        return EmbeddingInfo(model_key="fake:v1", model="fake", dims=3, query_prefix="q: ")

    def _embed_sync(self, texts: list[str]) -> np.ndarray:
        self.calls.append(list(texts))
        return np.array([[len(t), t.count("a"), 1.0] for t in texts], dtype=np.float32)


async def test_embed_uses_cache_and_prefixes(settings: Settings, tmp_path: Path) -> None:
    sqlite = SqliteCache(tmp_path / "cache.sqlite")
    await sqlite.open()
    try:
        cache = EmbeddingCache(sqlite)
        embedder = CountingEmbedder(settings)

        first, stats1 = await embedder.embed(["aa", "bbb"], "document", cache)
        assert first.shape == (2, 3) and stats1.computed == 2 and stats1.cached == 0
        second, stats2 = await embedder.embed(["bbb", "aaaa"], "document", cache)
        assert stats2.cached == 1 and stats2.computed == 1
        assert embedder.calls[-1] == ["aaaa"]
        np.testing.assert_array_equal(second[0], first[1])

        query, _ = await embedder.embed(["aa"], "query", cache)
        assert embedder.calls[-1] == ["q: aa"]  # queries get the prefix and a separate cache slot
        assert query[0][0] == len("q: aa")
    finally:
        await sqlite.close()


def test_fastembed_info_reflects_prefix_setting(settings: Settings) -> None:
    on = FastEmbedEmbedder(FastEmbedEmbedder.parse_params(), settings).info()
    off = FastEmbedEmbedder(
        FastEmbedEmbedder.parse_params({"use_query_prefix": False}), settings
    ).info()
    assert on.dims == 384 and on.query_prefix == BGE_QUERY_PREFIX
    assert off.query_prefix == ""


@pytest.mark.integration
async def test_fastembed_real_model_ranks_related_text_higher(settings: Settings) -> None:
    embedder = FastEmbedEmbedder(FastEmbedEmbedder.parse_params(), Settings(_env_file=None))
    docs, _ = await embedder.embed(
        ["The cat sat on the mat.", "Quarterly revenue rose 12 percent."], "document"
    )
    query, _ = await embedder.embed(["How much did revenue grow?"], "query")
    scores = docs @ query[0]
    assert docs.shape == (2, 384)
    assert scores[1] > scores[0]
