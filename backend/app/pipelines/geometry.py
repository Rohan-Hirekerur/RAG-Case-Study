"""Cached word geometry: page words per file, and their alignment per parsed document."""

from __future__ import annotations

import anyio

from app.core.documents import ParsedDocument
from app.core.geometry import (
    GEOMETRY_VERSION,
    DocumentGeometry,
    PageWords,
    align_document,
    extract_words,
)
from app.services.documents import DocumentInfo, DocumentService
from app.storage.artifacts import ArtifactStore


async def page_words(
    artifacts: ArtifactStore, documents: DocumentService, document: DocumentInfo
) -> list[PageWords]:
    """Every word on every page of the file, extracted once and cached by the file hash."""
    key = artifacts.make_key(
        kind="page_words",
        component_id="geometry.words",
        params={},
        upstream_key=document.sha256,
        version=GEOMETRY_VERSION,
    )
    if await artifacts.exists(key):
        return [PageWords.model_validate(p) for p in await artifacts.get_json(key)]
    data = await documents.read_bytes(document.id)
    pages = await anyio.to_thread.run_sync(extract_words, data)
    await artifacts.put_json(
        key=key,
        kind="page_words",
        payload=pages,
        component_id="geometry.words",
        upstream_key=document.sha256,
        params={},
        meta={"pages": len(pages), "words": sum(len(p.words) for p in pages)},
    )
    return pages


async def document_geometry(
    artifacts: ArtifactStore,
    documents: DocumentService,
    document: DocumentInfo,
    parsed_key: str,
) -> DocumentGeometry:
    """A parsed document's text placed on the file's words, cached per (parse, file)."""
    params = {"sha256": document.sha256}
    key = artifacts.make_key(
        kind="geometry",
        component_id="geometry.align",
        params=params,
        upstream_key=parsed_key,
        version=GEOMETRY_VERSION,
    )
    if await artifacts.exists(key):
        return DocumentGeometry.model_validate(await artifacts.get_json(key))
    parsed = ParsedDocument.model_validate(await artifacts.get_json(parsed_key))
    words = await page_words(artifacts, documents, document)
    geometry = await anyio.to_thread.run_sync(align_document, parsed, words)
    placed = sum(p.placed for p in geometry.pages)
    await artifacts.put_json(
        key=key,
        kind="geometry",
        payload=geometry,
        component_id="geometry.align",
        upstream_key=parsed_key,
        params=params,
        meta={"placed": placed, "tokens": sum(p.tokens for p in geometry.pages)},
    )
    return geometry
