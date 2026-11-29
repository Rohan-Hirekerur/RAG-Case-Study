"""Chroma server as the vector store. We supply the vectors (no Chroma embedding function)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.components.base import SearchHit, VectorStore
from app.core.documents import Chunk
from app.registry import ComponentMeta, CostClass, Egress, LatencyClass, Stage, register_component

UPSERT_BATCH = 256


class ChromaParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    space: Literal["cosine", "l2", "ip"] = Field(
        "cosine",
        description="Distance function for the HNSW index",
        json_schema_extra={
            "x-enum-labels": {"cosine": "Cosine", "l2": "Euclidean (L2)", "ip": "Inner product"}
        },
    )


def distance_to_score(distance: float, space: str) -> float:
    """Higher is better. Cosine/IP distances in Chroma are ``1 - similarity``."""
    if space in ("cosine", "ip"):
        return 1.0 - distance
    return -distance


def _metadata(chunk: Chunk) -> dict[str, Any]:
    return {
        "chunk_index": chunk.index,
        "start": chunk.start,
        "end": chunk.end,
        # Chroma metadata values must be scalars.
        "pages": ",".join(str(p) for p in chunk.pages),
    }


@register_component
class ChromaStore(VectorStore):
    meta = ComponentMeta(
        id="vector_store.chroma",
        stage=Stage.VECTOR_STORE,
        name="Chroma (HNSW)",
        summary=(
            "An open-source vector database running as a local server. Builds an approximate "
            "HNSW graph index over the vectors we give it."
        ),
        pros=[
            "Simple API, metadata filters, persists to disk",
            "Runs locally in its own container",
            "Apache-2.0 license",
        ],
        cons=[
            "HNSW is approximate: it can miss a true nearest neighbour",
            "Single-node; not built for billions of vectors",
            "No built-in keyword (BM25) search in this setup",
        ],
        best_for=["Prototypes and small-to-medium corpora"],
        latency=LatencyClass.FAST,
        cost=CostClass.FREE,
        egress=Egress.LOCAL,
        license="Apache-2.0",
        phase=1,
        tags=["baseline", "ann"],
        requires={"python_packages": ["chromadb"]},
    )
    Params = ChromaParams

    @property
    def space(self) -> str:
        return ChromaParams.model_validate(self.params.model_dump()).space

    async def _client(self) -> Any:
        import chromadb

        return await chromadb.AsyncHttpClient(
            host=self.settings.chroma_host, port=self.settings.chroma_port
        )

    async def _collection(self, name: str, create: bool) -> Any:
        client = await self._client()
        if create:
            return await client.get_or_create_collection(
                name=name,
                configuration={"hnsw": {"space": self.space}},
                embedding_function=None,
            )
        return await client.get_collection(name=name, embedding_function=None)

    async def upsert(self, collection: str, chunks: Sequence[Chunk], vectors: np.ndarray) -> int:
        if len(chunks) != len(vectors):
            raise ValueError("chunks and vectors must have the same length")
        coll = await self._collection(collection, create=True)
        for start in range(0, len(chunks), UPSERT_BATCH):
            batch = chunks[start : start + UPSERT_BATCH]
            await coll.upsert(
                ids=[c.id for c in batch],
                embeddings=np.asarray(vectors[start : start + UPSERT_BATCH], dtype=np.float32),
                documents=[c.text for c in batch],
                metadatas=[_metadata(c) for c in batch],
            )
        return int(await coll.count())

    async def search(self, collection: str, vector: np.ndarray, k: int) -> list[SearchHit]:
        coll = await self._collection(collection, create=False)
        result = await coll.query(
            query_embeddings=[np.asarray(vector, dtype=np.float32)],
            n_results=k,
            include=["documents", "metadatas", "distances"],
        )
        ids = result["ids"][0]
        distances = (result.get("distances") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        space = self.space
        return [
            SearchHit(
                id=ids[i],
                distance=float(distances[i]),
                score=distance_to_score(float(distances[i]), space),
                document=documents[i] or "",
                metadata=dict(metadatas[i] or {}),
            )
            for i in range(len(ids))
        ]

    async def count(self, collection: str) -> int:
        try:
            coll = await self._collection(collection, create=False)
        except Exception:  # Chroma raises different errors for missing collections by version
            return 0
        return int(await coll.count())

    async def delete(self, collection: str) -> None:
        client = await self._client()
        try:
            await client.delete_collection(name=collection)
        except Exception:  # already gone
            return
