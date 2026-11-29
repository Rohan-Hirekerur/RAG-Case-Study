"""Run handlers for ingest and query, plus the request models that validate their params."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.components.base import VectorStore
from app.core.config import (
    PipelineConfig,
    apply_overrides,
    load_recipe,
    normalize_config,
)
from app.eval.goldsets import GoldItem, load_goldsets
from app.pipelines.bridge import run_graph
from app.pipelines.chunking import load_chunks
from app.pipelines.deps import PipelineDeps, ingest_keys
from app.pipelines.ingest import build_ingest_graph, load_parsed
from app.pipelines.query import build_query_graph
from app.runs.manager import RunContext
from app.services.documents import IngestSummary
from app.storage.types import utcnow


class IngestRequiredError(RuntimeError):
    pass


class IngestParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    recipe: str = "naive"
    overrides: dict[str, dict[str, Any]] = Field(
        default_factory=dict, description='Per-slot parameter overrides, e.g. {"chunker": {...}}'
    )


class QueryParams(IngestParams):
    question: str = Field(min_length=1, max_length=2000)
    gold_item_id: str | None = Field(None, description="Golden question to score against")


def resolve_config(
    deps: PipelineDeps, recipe: str, overrides: dict[str, dict[str, Any]]
) -> PipelineConfig:
    config = load_recipe(deps.settings.recipes_dir, recipe)
    return normalize_config(apply_overrides(config, overrides), deps.registry)


def make_validators(deps: PipelineDeps) -> tuple[Any, Any]:
    """Validate run params up front (bad recipes or params fail with 4xx, not a failed run)."""

    def validate_ingest(raw: dict[str, Any]) -> dict[str, Any]:
        params = IngestParams.model_validate(raw)
        config = resolve_config(deps, params.recipe, params.overrides)
        return {**params.model_dump(), "config": config.model_dump(mode="json")}

    def validate_query(raw: dict[str, Any]) -> dict[str, Any]:
        params = QueryParams.model_validate({k: v for k, v in raw.items() if k != "config"})
        params.question = params.question.strip()
        config = resolve_config(deps, params.recipe, params.overrides)
        return {**params.model_dump(), "config": config.model_dump(mode="json")}

    return validate_ingest, validate_query


def find_gold_item(
    deps: PipelineDeps, sample_id: str | None, item_id: str | None, question: str
) -> GoldItem | None:
    if not sample_id:
        return None
    goldset = load_goldsets(deps.settings.samples_dir).get(sample_id)
    if goldset is None:
        return None
    if item_id:
        return goldset.item(item_id)
    # A typed question that exactly matches a golden one is scored too.
    wanted = " ".join(question.lower().split())
    return next((i for i in goldset.items if " ".join(i.question.lower().split()) == wanted), None)


def ingest_handler(deps: PipelineDeps) -> Any:
    async def run_ingest(ctx: RunContext) -> dict[str, Any]:
        config = PipelineConfig.model_validate(ctx.params["config"])
        document = await deps.documents.get(ctx.params["document_id"])
        keys = ingest_keys(deps, document.sha256, config.ingest)
        final = await run_graph(
            build_ingest_graph(deps),
            {
                "document_id": document.id,
                "filename": document.filename,
                "sha256": document.sha256,
                "config": config.ingest.model_dump(mode="json"),
                "keys": keys,
            },
            ctx,
        )
        chunks = len(final.get("chunks", []))
        await deps.documents.record_ingest(
            document.id,
            IngestSummary(
                run_id=ctx.run_id,
                index_key=keys.index,
                collection=keys.collection,
                chunks=chunks,
                recipe=config.name,
                finished_at=utcnow(),
            ),
        )
        return {
            "document_id": document.id,
            "collection": keys.collection,
            "chunks": chunks,
            "pages": len(final["parsed"].pages) if final.get("parsed") else None,
            "keys": {
                "parse": keys.parse,
                "parsed": keys.parsed,
                "chunk": keys.chunk,
                "chunked": keys.chunked,
                "embed": keys.embed,
                "index": keys.index,
            },
        }

    return run_ingest


def query_handler(deps: PipelineDeps) -> Any:
    async def run_query(ctx: RunContext) -> dict[str, Any]:
        config = PipelineConfig.model_validate(ctx.params["config"])
        document = await deps.documents.get(ctx.params["document_id"])
        keys = ingest_keys(deps, document.sha256, config.ingest)
        store = deps.create(config.ingest.store, VectorStore)
        if not await deps.artifacts.exists(keys.index) or await store.count(keys.collection) == 0:
            raise IngestRequiredError(
                "This document has not been ingested with these settings yet. Run Ingest first."
            )
        question = ctx.params["question"]
        gold = find_gold_item(deps, document.sample_id, ctx.params.get("gold_item_id"), question)
        # Parsed text and chunks are only needed to trace evidence for golden questions.
        parsed = await load_parsed(deps, keys.parsed) if gold else None
        chunks = await load_chunks(deps, keys.chunked) if gold else None
        final = await run_graph(
            build_query_graph(deps),
            {
                "question": question,
                "config": config.model_dump(mode="json"),
                "keys": keys,
                "gold_item": gold,
                "parsed": parsed,
                "chunks": chunks,
            },
            ctx,
        )
        generation = final["generation"]
        citations = final["citations"]
        evaluation = final.get("evaluation")
        return {
            "document_id": document.id,
            "question": question,
            "answer": generation.text,
            "provider": generation.provider,
            "model": generation.model,
            "citations": [c.model_dump(mode="json") for c in citations.citations],
            "gold_item_id": gold.id if gold else None,
            "metrics": {
                k: evaluation.get(k) for k in ("hit_at_k", "mrr", "key_fact_recall", "lost_at")
            }
            if evaluation
            else None,
        }

    return run_query
