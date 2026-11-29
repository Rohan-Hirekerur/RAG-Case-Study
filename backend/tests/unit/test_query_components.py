"""Retriever, context builder and citation checker, with in-memory fakes."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from app.components.base import SearchHit, VectorStore
from app.components.citations.inline import InlineCitations, marker_numbers, split_sentences
from app.components.context.simple import SimpleContextBuilder, format_pages
from app.components.retrievers.dense import DenseRetriever
from app.components.stores.chroma import ChromaStore, distance_to_score
from app.core.documents import Chunk, RetrievedChunk, approx_tokens
from app.settings import Settings
from tests.unit.test_ingest_components import CountingEmbedder


class MemoryStore(VectorStore):
    meta = ChromaStore.meta

    def __init__(self, settings: Settings) -> None:
        super().__init__(ChromaStore.parse_params(), settings)
        self.rows: dict[str, list[tuple[Chunk, np.ndarray]]] = {}

    async def upsert(self, collection: str, chunks: Sequence[Chunk], vectors: np.ndarray) -> int:
        self.rows.setdefault(collection, []).extend(zip(chunks, vectors, strict=True))
        return len(self.rows[collection])

    async def search(self, collection: str, vector: np.ndarray, k: int) -> list[SearchHit]:
        scored = []
        for chunk, vec in self.rows.get(collection, []):
            sim = float(vec @ vector / (np.linalg.norm(vec) * np.linalg.norm(vector)))
            scored.append(
                SearchHit(
                    id=chunk.id,
                    distance=1 - sim,
                    score=sim,
                    document=chunk.text,
                    metadata={"chunk_index": chunk.index, "pages": ",".join(map(str, chunk.pages))},
                )
            )
        return sorted(scored, key=lambda h: -h.score)[:k]

    async def count(self, collection: str) -> int:
        return len(self.rows.get(collection, []))

    async def delete(self, collection: str) -> None:
        self.rows.pop(collection, None)


def _chunk(i: int, text: str, pages: list[int]) -> Chunk:
    return Chunk(
        id=f"c{i}", index=i, text=text, embed_text=text, start=0, end=len(text), pages=pages
    )


async def test_dense_retriever_ranks_and_filters(settings: Settings) -> None:
    embedder = CountingEmbedder(settings)
    store = MemoryStore(settings)
    chunks = [_chunk(0, "aaaa", [1]), _chunk(1, "bbbbbbbb", [2, 3]), _chunk(2, "ab", [4])]
    vectors, _ = await embedder.embed([c.text for c in chunks], "document")
    await store.upsert("col", chunks, vectors)

    retriever = DenseRetriever(DenseRetriever.parse_params({"top_k": 2}), settings)
    result = await retriever.retrieve("aaaaa", embedder=embedder, store=store, collection="col")
    assert [h.rank for h in result.hits] == [1, 2]
    assert result.hits[0].score >= result.hits[1].score
    assert result.query_text == "q: aaaaa"
    assert len(result.hits) == 2

    strict = DenseRetriever(DenseRetriever.parse_params({"top_k": 3, "min_score": 0.999}), settings)
    filtered = await strict.retrieve("bbbb", embedder=embedder, store=store, collection="col")
    assert all(h.score >= 0.999 for h in filtered.hits)
    assert [h.rank for h in filtered.hits] == list(range(1, len(filtered.hits) + 1))
    assert filtered.hits[0].pages == [2, 3]


def test_distance_to_score() -> None:
    assert distance_to_score(0.25, "cosine") == 0.75
    assert distance_to_score(4.0, "l2") == -4.0


def _hit(i: int, text: str, pages: list[int]) -> RetrievedChunk:
    return RetrievedChunk(chunk_id=f"c{i}", rank=i, score=1 - i / 10, text=text, pages=pages)


def test_context_numbers_sources_and_respects_budget(settings: Settings) -> None:
    hits = [_hit(1, "x" * 400, [3]), _hit(2, "y" * 4000, [4, 5]), _hit(3, "z" * 400, [])]
    builder = SimpleContextBuilder(
        SimpleContextBuilder.parse_params({"token_budget": 300}), settings
    )
    result = builder.build("q?", hits)

    assert [i.chunk_id for i in result.items] == ["c1", "c3"]
    assert [i.number for i in result.items] == [1, 2]  # numbers stay contiguous after a drop
    assert result.dropped == ["c2"]
    assert result.text.startswith("[1] (page 3)\n")
    assert "[2] (page ?)" in result.text
    assert result.tokens <= 300
    assert result.tokens == approx_tokens(result.text)


def test_format_pages() -> None:
    assert format_pages([]) == "?"
    assert format_pages([7]) == "7"
    assert format_pages([2, 3, 4]) == "2-4"


def test_marker_parsing_and_sentences() -> None:
    assert marker_numbers("A [1]. B [2, 3][4]. C [5; 6]") == [1, 2, 3, 4, 5, 6]
    assert split_sentences("One [1]. Two! Three?") == ["One [1].", "Two!", "Three?"]


def test_inline_citations_validate_against_context(settings: Settings) -> None:
    builder = SimpleContextBuilder(SimpleContextBuilder.parse_params(), settings)
    context = builder.build("q", [_hit(1, "alpha", [2]), _hit(2, "beta", [5])])
    citer = InlineCitations(InlineCitations.parse_params(), settings)
    assert "[1]" in citer.instructions()

    result = citer.postprocess("Alpha is true [1]. Beta too [2][1]. Gamma [7]. No cite.", context)
    assert [(c.number, c.valid, c.occurrences) for c in result.citations] == [
        (1, True, 2),
        (2, True, 1),
        (7, False, 1),
    ]
    assert result.citations[1].pages == [5]
    assert result.invalid_numbers == [7]
    assert (result.sentences, result.cited_sentences) == (4, 3)
    assert result.coverage == 0.75
    assert not result.abstained
    assert citer.postprocess("I don't know based on the sources.", context).abstained
