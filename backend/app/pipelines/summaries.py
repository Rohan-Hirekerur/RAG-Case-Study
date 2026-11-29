"""Compact, UI-friendly summaries of stage outputs, sent in ``stage.artifact`` events.

Events are stored, so they carry previews; full outputs stay in the artifact store and the UI
fetches them by ``artifact_key`` when needed.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from typing import Any

from app.components.base import EmbeddingInfo
from app.core.documents import Chunk, ParsedDocument, approx_tokens

PAGE_PREVIEW_CHARS = 1500
CHUNK_PREVIEW_COUNT = 60
CHUNK_PREVIEW_CHARS = 600


def parse_summary(doc: ParsedDocument, key: str, cached: bool) -> dict[str, Any]:
    return {
        "artifact_key": key,
        "cached": cached,
        "parser": doc.parser_id,
        "page_count": len(doc.pages),
        "total_chars": len(doc.canonical_text),
        "element_count": len(doc.elements),
        "warnings": doc.warnings,
        "pages": [
            {
                "number": page.number,
                "chars": page.char_count,
                "has_text_layer": page.has_text_layer,
                "text": doc.canonical_text[page.start : page.end][:PAGE_PREVIEW_CHARS],
                "truncated": page.char_count > PAGE_PREVIEW_CHARS,
            }
            for page in doc.pages
        ],
    }


def chunk_summary(chunks: Sequence[Chunk], key: str, cached: bool, chunker: str) -> dict[str, Any]:
    sizes = [len(c.text) for c in chunks]
    return {
        "artifact_key": key,
        "cached": cached,
        "chunker": chunker,
        "count": len(chunks),
        "sizes": sizes,
        "stats": {
            "min": min(sizes, default=0),
            "max": max(sizes, default=0),
            "mean": round(statistics.fmean(sizes), 1) if sizes else 0,
            "median": statistics.median(sizes) if sizes else 0,
        },
        "chunks": [
            {
                "id": c.id,
                "index": c.index,
                "pages": c.pages,
                "chars": len(c.text),
                "tokens": approx_tokens(c.text),
                "text": c.text[:CHUNK_PREVIEW_CHARS],
                "truncated": len(c.text) > CHUNK_PREVIEW_CHARS,
            }
            for c in chunks[:CHUNK_PREVIEW_COUNT]
        ],
        "preview_count": min(len(chunks), CHUNK_PREVIEW_COUNT),
    }


def embed_summary(
    info: EmbeddingInfo,
    chunks: Sequence[Chunk],
    sample_vector: Sequence[float],
    key: str,
    cached: bool,
    computed: int,
    from_cache: int,
    embedder: str,
) -> dict[str, Any]:
    over = [
        c.id for c in chunks if info.max_tokens and approx_tokens(c.embed_text) > info.max_tokens
    ]
    return {
        "artifact_key": key,
        "cached": cached,
        "embedder": embedder,
        "model": info.model,
        "dims": info.dims,
        "max_tokens": info.max_tokens,
        "count": len(chunks),
        "computed": computed,
        "from_cache": from_cache,
        "over_token_limit": over,
        "query_prefix": info.query_prefix,
        "document_prefix": info.document_prefix,
        "sample_vector": [round(float(x), 4) for x in sample_vector[:12]],
        "bytes_per_vector": info.dims * 4,
    }
