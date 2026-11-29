"""Chunk lab: chunk lists by artifact key, typed chunk-run results and the tokenizer catalogue."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import ServicesDep
from app.core.documents import Chunk
from app.core.runs import RunKind, RunStatus
from app.core.tokenizers import TOKENIZERS, TokenizerSpec
from app.pipelines.chunk_lab import ChunkLabResult
from app.storage.artifacts import ArtifactNotFoundError

router = APIRouter(tags=["chunk"])


@router.get("/chunks/{key}", response_model=list[Chunk])
async def get_chunks(key: str, services: ServicesDep) -> list[Chunk]:
    """A chunker's or enricher's full output, by the artifact key from a run."""
    ref = await services.artifacts.get_ref(key)
    if ref is None or ref.kind != "chunks":
        raise ArtifactNotFoundError(key)
    return [Chunk.model_validate(c) for c in await services.artifacts.get_json(key)]


@router.get("/runs/{run_id}/chunk-result", response_model=ChunkLabResult)
async def chunk_result(run_id: str, services: ServicesDep) -> ChunkLabResult:
    """The typed result of a completed chunk run."""
    run = await services.runs.get(run_id)
    if run.kind != RunKind.CHUNK or run.status != RunStatus.COMPLETED or not run.result:
        raise ArtifactNotFoundError(f"chunk result of {run_id}")
    return ChunkLabResult.model_validate(run.result)


@router.get("/tokenizers", response_model=list[TokenizerSpec])
async def tokenizers() -> list[TokenizerSpec]:
    """Embedding-model tokenizers the chunk lab can measure with, and their token limits."""
    return list(TOKENIZERS.values())
