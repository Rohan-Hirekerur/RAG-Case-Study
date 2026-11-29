"""Chunk a parsed document and apply enrichers, caching every step by content key.

Used by the ingestion graph and by the Chunk lab, so a lab run warms the cache for ingest and
the other way round. A chunker's trace (the semantic distance curve, or a record of LLM calls)
is stored next to its chunks.
"""

from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel

from app.components.base import Chunker, Enricher
from app.core.config import Slot
from app.core.documents import Chunk, ParsedDocument
from app.pipelines.deps import PipelineDeps, chunk_keys
from app.pipelines.parsing import stage_context


class ChunkOutcome(BaseModel):
    chunks: list[Chunk]
    key: str = ""
    chunk_key: str = ""
    cached: bool = False
    steps: list[dict[str, Any]] = []
    trace: dict[str, Any] | None = None


def trace_key(deps: PipelineDeps, chunk_key: str) -> str:
    return deps.artifacts.make_key(
        kind="chunk_trace", component_id="trace", params={}, upstream_key=chunk_key, version="1"
    )


async def load_chunks(deps: PipelineDeps, key: str) -> list[Chunk]:
    return [Chunk.model_validate(c) for c in await deps.artifacts.get_json(key)]


async def chunk_document(
    deps: PipelineDeps,
    *,
    parsed: ParsedDocument,
    parsed_key: str,
    chunker_slot: Slot,
    enrichers: list[Slot],
    stage_slug: str = "chunk",
) -> ChunkOutcome:
    """The final chunks (after all enrichers), with per-step timing and cache flags.

    Each step's ``seconds`` is the time it took when first computed, kept in the artifact's
    metadata, so a cached result still reports what the step costs.
    """
    keys = chunk_keys(deps, parsed_key, chunker_slot, enrichers)
    slots = [chunker_slot, *enrichers]
    chunks: list[Chunk] = []
    trace: dict[str, Any] | None = None
    steps: list[dict[str, Any]] = []
    for index, (slot, key) in enumerate(zip(slots, keys, strict=True)):
        ref = await deps.artifacts.get_ref(key)
        if ref is not None:
            chunks = await load_chunks(deps, key)
            if index == 0 and await deps.artifacts.exists(trace_key(deps, key)):
                trace = await deps.artifacts.get_json(trace_key(deps, key))
            steps.append(
                {
                    "component": slot.id,
                    "key": key,
                    "cached": True,
                    "seconds": ref.meta.get("seconds"),
                }
            )
            continue
        context = stage_context(deps, stage_slug)
        started = time.perf_counter()
        if index == 0:
            chunker = deps.create(slot, Chunker)
            chunks = await chunker.achunk(parsed, context)
            trace = chunker.last_trace
        else:
            enricher = deps.create(slot, Enricher)
            chunks = await enricher.enrich(chunks, parsed, context)
        seconds = round(time.perf_counter() - started, 3)
        await deps.artifacts.put_json(
            key=key,
            kind="chunks",
            payload=chunks,
            component_id=slot.id,
            upstream_key=keys[index - 1] if index else parsed_key,
            params=slot.params,
            meta={"count": len(chunks), "seconds": seconds},
        )
        if index == 0 and trace is not None:
            await deps.artifacts.put_json(
                key=trace_key(deps, key),
                kind="chunk_trace",
                payload=trace,
                component_id=slot.id,
                upstream_key=key,
                params={},
                meta={"kind": trace.get("kind")},
            )
        steps.append({"component": slot.id, "key": key, "cached": False, "seconds": seconds})
    return ChunkOutcome(
        chunks=chunks,
        key=keys[-1],
        chunk_key=keys[0],
        cached=all(bool(s["cached"]) for s in steps),
        steps=steps,
        trace=trace,
    )
