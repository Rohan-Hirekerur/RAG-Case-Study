"""The ingestion graph: parse → chunk → embed → index, each stage cached by content key."""

from __future__ import annotations

import io
from typing import Any, TypedDict

import anyio
import numpy as np
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.components.base import Chunker, Embedder, Parser, VectorStore
from app.core.config import IngestConfig
from app.core.documents import Chunk, ParsedDocument
from app.core.events import EventType
from app.pipelines.bridge import emit, emit_metric, stage
from app.pipelines.deps import IngestKeys, PipelineDeps
from app.pipelines.summaries import chunk_summary, embed_summary, parse_summary

EMBED_BATCH = 32


class IngestState(TypedDict, total=False):
    document_id: str
    filename: str
    sha256: str
    config: dict[str, Any]
    keys: IngestKeys
    parsed: ParsedDocument
    chunks: list[Chunk]
    vectors: np.ndarray
    index: dict[str, Any]


def _config(state: IngestState) -> IngestConfig:
    return IngestConfig.model_validate(state["config"])


async def load_parsed(deps: PipelineDeps, key: str) -> ParsedDocument:
    return ParsedDocument.model_validate(await deps.artifacts.get_json(key))


async def load_chunks(deps: PipelineDeps, key: str) -> list[Chunk]:
    return [Chunk.model_validate(c) for c in await deps.artifacts.get_json(key)]


def build_ingest_graph(deps: PipelineDeps) -> CompiledStateGraph[Any, Any, Any, Any]:
    async def parse(state: IngestState) -> dict[str, Any]:
        cfg, keys = _config(state), state["keys"]
        async with stage("load-parse", component=cfg.parser.id) as timer:
            if await deps.artifacts.exists(keys.parse):
                parsed = await load_parsed(deps, keys.parse)
                timer.cached = True
            else:
                parser = deps.create(cfg.parser, Parser)
                data = await deps.documents.read_bytes(state["document_id"])
                parsed = await anyio.to_thread.run_sync(parser.parse, data, state["filename"])
                await deps.artifacts.put_json(
                    key=keys.parse,
                    kind="parsed",
                    payload=parsed,
                    component_id=cfg.parser.id,
                    upstream_key=state["sha256"],
                    params=cfg.parser.params,
                    meta={"pages": len(parsed.pages), "chars": len(parsed.canonical_text)},
                )
            emit(
                EventType.STAGE_ARTIFACT,
                "load-parse",
                parse_summary(parsed, keys.parse, timer.cached),
            )
            emit_metric("load-parse", "pages", len(parsed.pages))
            emit_metric("load-parse", "characters", len(parsed.canonical_text))
        return {"parsed": parsed}

    async def chunk(state: IngestState) -> dict[str, Any]:
        cfg, keys = _config(state), state["keys"]
        async with stage("chunk", component=cfg.chunker.id) as timer:
            if await deps.artifacts.exists(keys.chunk):
                chunks = await load_chunks(deps, keys.chunk)
                timer.cached = True
            else:
                chunker = deps.create(cfg.chunker, Chunker)
                chunks = await anyio.to_thread.run_sync(chunker.chunk, state["parsed"])
                await deps.artifacts.put_json(
                    key=keys.chunk,
                    kind="chunks",
                    payload=chunks,
                    component_id=cfg.chunker.id,
                    upstream_key=keys.parse,
                    params=cfg.chunker.params,
                    meta={"count": len(chunks)},
                )
            emit(
                EventType.STAGE_ARTIFACT,
                "chunk",
                chunk_summary(chunks, keys.chunk, timer.cached, cfg.chunker.id),
            )
            emit_metric("chunk", "chunks", len(chunks))
        return {"chunks": chunks}

    async def embed(state: IngestState) -> dict[str, Any]:
        cfg, keys, chunks = _config(state), state["keys"], state["chunks"]
        embedder = deps.create(cfg.embedder, Embedder)
        info = embedder.info()
        computed = from_cache = 0
        async with stage("embed", component=cfg.embedder.id, model=info.model) as timer:
            if await deps.artifacts.exists(keys.embed):
                vectors = np.load(io.BytesIO(await deps.artifacts.get_bytes(keys.embed)))
                timer.cached = True
                from_cache = len(chunks)
            else:
                parts: list[np.ndarray] = []
                texts = [c.embed_text for c in chunks]
                for start in range(0, len(texts), EMBED_BATCH):
                    batch, stats = await embedder.embed(
                        texts[start : start + EMBED_BATCH], "document", deps.embedding_cache
                    )
                    parts.append(batch)
                    computed += stats.computed
                    from_cache += stats.cached
                    done = min(start + EMBED_BATCH, len(texts))
                    emit(
                        EventType.STAGE_PROGRESS,
                        "embed",
                        {
                            "current": done,
                            "total": len(texts),
                            "message": f"{done} of {len(texts)} chunks",
                        },
                    )
                vectors = (
                    np.vstack(parts).astype(np.float32)
                    if parts
                    else np.zeros((0, info.dims), dtype=np.float32)
                )
                buffer = io.BytesIO()
                np.save(buffer, vectors)
                await deps.artifacts.put_bytes(
                    key=keys.embed,
                    kind="embeddings",
                    filename="vectors.npy",
                    data=buffer.getvalue(),
                    component_id=cfg.embedder.id,
                    upstream_key=keys.chunk,
                    params=cfg.embedder.params,
                    meta={"count": len(chunks), "dims": info.dims, "model": info.model},
                )
            sample = vectors[0].tolist() if len(vectors) else []
            emit(
                EventType.STAGE_ARTIFACT,
                "embed",
                embed_summary(
                    info,
                    chunks,
                    sample,
                    keys.embed,
                    timer.cached,
                    computed,
                    from_cache,
                    cfg.embedder.id,
                ),
            )
            emit_metric("embed", "vectors", len(vectors))
            emit_metric("embed", "dimensions", info.dims)
        return {"vectors": vectors}

    async def index(state: IngestState) -> dict[str, Any]:
        cfg, keys, chunks = _config(state), state["keys"], state["chunks"]
        store = deps.create(cfg.store, VectorStore)
        async with stage("index", component=cfg.store.id) as timer:
            existing = await store.count(keys.collection)
            if await deps.artifacts.exists(keys.index) and existing == len(chunks):
                count = existing
                timer.cached = True
            else:
                await store.delete(keys.collection)  # drop any half-built collection
                count = await store.upsert(keys.collection, chunks, state["vectors"])
                await deps.artifacts.put_json(
                    key=keys.index,
                    kind="index",
                    payload={"collection": keys.collection, "count": count},
                    component_id=cfg.store.id,
                    upstream_key=keys.embed,
                    params=cfg.store.params,
                    meta={"collection": keys.collection, "count": count},
                )
            manifest = {
                "artifact_key": keys.index,
                "cached": timer.cached,
                "store": cfg.store.id,
                "collection": keys.collection,
                "count": count,
                "params": cfg.store.params,
            }
            emit(EventType.STAGE_ARTIFACT, "index", manifest)
            emit_metric("index", "vectors_indexed", count)
        return {"index": manifest}

    graph = StateGraph(IngestState)
    graph.add_node("parse", parse)
    graph.add_node("chunk_text", chunk)
    graph.add_node("embed_chunks", embed)
    graph.add_node("build_index", index)
    graph.add_edge(START, "parse")
    graph.add_edge("parse", "chunk_text")
    graph.add_edge("chunk_text", "embed_chunks")
    graph.add_edge("embed_chunks", "build_index")
    graph.add_edge("build_index", END)
    return graph.compile()
