"""Dense top-k: embed the query, return the k nearest chunks by vector similarity."""

from __future__ import annotations

import time

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import Embedder, RetrievalResult, Retriever, VectorStore
from app.core.documents import RetrievedChunk
from app.llm.cache import EmbeddingCache
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component


class DenseParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    top_k: int = Field(5, ge=1, le=50, description="How many chunks to return")
    min_score: float | None = Field(
        None,
        ge=-1.0,
        le=1.0,
        description="Drop hits below this similarity (leave empty to keep all k)",
        json_schema_extra={"x-widget": "number"},
    )


def parse_pages(value: object) -> list[int]:
    if isinstance(value, str):
        return [int(p) for p in value.split(",") if p.strip().isdigit()]
    return []


@register_component
class DenseRetriever(Retriever):
    meta = ComponentMeta(
        id="retriever.dense",
        stage=Stage.RETRIEVER,
        name="Dense top-k",
        summary="Embeds the question and returns the k chunks whose vectors are closest to it.",
        pros=[
            "Finds paraphrases and synonyms that keyword search misses",
            "One vector search: fast and simple",
        ],
        cons=[
            "Weak on exact identifiers, part numbers and rare names",
            "Always returns k results, even when none are relevant",
            "Only as good as the chunks and the embedding model",
        ],
        best_for=["Natural-language questions over prose"],
        latency=LatencyClass.FAST,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="MIT",
        phase=1,
        tags=["baseline", "dense"],
    )
    Params = DenseParams

    async def retrieve(
        self,
        query: str,
        *,
        embedder: Embedder,
        store: VectorStore,
        collection: str,
        cache: EmbeddingCache | None = None,
    ) -> RetrievalResult:
        params = DenseParams.model_validate(self.params.model_dump())
        vectors, stats = await embedder.embed([query], "query", cache)
        started = time.perf_counter()
        found = await store.search(collection, vectors[0], params.top_k)
        search_ms = round((time.perf_counter() - started) * 1000, 1)
        kept = [h for h in found if params.min_score is None or h.score >= params.min_score]
        hits = [
            RetrievedChunk(
                chunk_id=hit.id,
                rank=rank,
                score=round(hit.score, 4),
                text=hit.document,
                pages=parse_pages(hit.metadata.get("pages")),
                chunk_index=int(hit.metadata["chunk_index"])
                if "chunk_index" in hit.metadata
                else None,
                meta={"distance": round(hit.distance, 4)},
            )
            for rank, hit in enumerate(kept, start=1)
        ]
        return RetrievalResult(
            hits=hits,
            query_text=embedder.prefixed([query], "query")[0],
            query_vector_preview=[round(float(x), 4) for x in vectors[0][:8]],
            embed_ms=stats.duration_ms,
            search_ms=search_ms,
        )
