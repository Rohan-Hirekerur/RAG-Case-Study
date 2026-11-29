"""The Chunk lab run: parse (cached), chunk, enrich, then measure what chunking did."""

from __future__ import annotations

from typing import Any, TypedDict

import anyio
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Slot, normalize_enricher, normalize_slot, normalize_transform
from app.core.documents import ParsedDocument
from app.core.events import EventType
from app.core.tokenizers import DEFAULT_TOKENIZER, TokenizerId, get_counter
from app.eval.chunk_metrics import ChunkMetrics, chunk_metrics
from app.eval.goldsets import load_goldsets
from app.pipelines.bridge import emit, emit_metric, run_graph, stage
from app.pipelines.chunking import chunk_document
from app.pipelines.deps import PipelineDeps
from app.pipelines.parsing import parse_document
from app.registry import Stage
from app.runs.manager import RunContext
from app.services.documents import DocumentInfo


class ChunkLabParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    parser: Slot = Slot(id="parser.pdfplumber")
    transforms: list[Slot] = Field(default_factory=list)
    chunker: Slot = Slot(id="chunker.recursive")
    enrichers: list[Slot] = Field(default_factory=list)
    tokenizer: TokenizerId = Field(
        DEFAULT_TOKENIZER, description="Embedding model whose tokens and limit are checked"
    )
    label: str = Field("", max_length=20, description="Shown in the UI, e.g. 'A' or 'B'")


def validate_chunk_lab(deps: PipelineDeps) -> Any:
    def validate(raw: dict[str, Any]) -> dict[str, Any]:
        params = ChunkLabParams.model_validate(raw)
        params.parser = normalize_slot(params.parser, deps.registry, Stage.PARSER)
        params.transforms = [normalize_transform(t, deps.registry) for t in params.transforms]
        params.chunker = normalize_slot(params.chunker, deps.registry, Stage.CHUNKER)
        params.enrichers = [normalize_enricher(e, deps.registry) for e in params.enrichers]
        return params.model_dump(mode="json")

    return validate


class ChunkLabResult(BaseModel):
    """What a chunk run returns (its ``result``) and what the lab UI renders."""

    document_id: str
    parsed_key: str = Field(description="GET /parsed/{key}: the document that was chunked")
    key: str = Field(description="GET /chunks/{key}: the final chunks, after enrichers")
    chunk_key: str = Field(description="The chunker's own output, before enrichers")
    parser: str
    transforms: list[str] = Field(default_factory=list)
    chunker: str
    chunker_params: dict[str, Any] = Field(default_factory=dict)
    enrichers: list[str] = Field(default_factory=list)
    tokenizer: str
    label: str = ""
    cached: bool = False
    steps: list[dict[str, Any]] = Field(default_factory=list)
    metrics: ChunkMetrics
    trace: dict[str, Any] | None = Field(
        None, description="How the chunker decided, e.g. the semantic distance curve"
    )


class _State(TypedDict, total=False):
    params: dict[str, Any]
    document: DocumentInfo
    parsed: ParsedDocument
    parsed_key: str
    result: dict[str, Any]


def build_chunk_lab_graph(deps: PipelineDeps) -> CompiledStateGraph[Any, Any, Any, Any]:
    async def parse(state: _State) -> dict[str, Any]:
        params = ChunkLabParams.model_validate(state["params"])
        document = state["document"]
        async with stage("load-parse", component=params.parser.id) as timer:
            outcome = await parse_document(
                deps,
                document_id=document.id,
                filename=document.filename,
                sha256=document.sha256,
                parser_slot=params.parser,
                transforms=params.transforms,
            )
            timer.cached = outcome.cached
            emit_metric("load-parse", "elements", len(outcome.document.elements))
        return {"parsed": outcome.document, "parsed_key": outcome.key}

    async def chunk(state: _State) -> dict[str, Any]:
        params = ChunkLabParams.model_validate(state["params"])
        document, parsed = state["document"], state["parsed"]
        async with stage(
            "chunk",
            component=params.chunker.id,
            enrichers=[e.id for e in params.enrichers],
            label=params.label,
        ) as timer:
            outcome = await chunk_document(
                deps,
                parsed=parsed,
                parsed_key=state["parsed_key"],
                chunker_slot=params.chunker,
                enrichers=params.enrichers,
            )
            timer.cached = outcome.cached
            goldset = (
                load_goldsets(deps.settings.samples_dir).get(document.sample_id)
                if document.sample_id
                else None
            )
            seconds = sum(float(s.get("seconds") or 0) for s in outcome.steps)
            # In a worker thread: the first use of a tokenizer downloads it (a few hundred KB).
            metrics = await anyio.to_thread.run_sync(
                lambda: chunk_metrics(
                    parsed,
                    outcome.chunks,
                    get_counter(params.tokenizer),
                    goldset=goldset,
                    seconds=seconds,
                )
            )
            emit(
                EventType.STAGE_ARTIFACT,
                "chunk",
                {
                    "artifact_key": outcome.key,
                    "cached": outcome.cached,
                    "chunker": params.chunker.id,
                    "enrichers": [e.id for e in params.enrichers],
                    "label": params.label,
                    "steps": outcome.steps,
                    "count": metrics.count,
                    "flags": [f.model_dump() for f in metrics.flags],
                },
            )
            emit_metric("chunk", "chunks", metrics.count)
            emit_metric("chunk", "truncated", len(metrics.tokens.truncated))
            emit_metric("chunk", "tables_cut", sum(t.defective for t in metrics.split_tables))
            if metrics.containment:
                emit_metric("chunk", "evidence_containment", metrics.containment.rate)
        result = ChunkLabResult(
            document_id=document.id,
            parsed_key=state["parsed_key"],
            key=outcome.key,
            chunk_key=outcome.chunk_key,
            parser=params.parser.id,
            transforms=[t.id for t in params.transforms],
            chunker=params.chunker.id,
            chunker_params=params.chunker.params,
            enrichers=[e.id for e in params.enrichers],
            tokenizer=params.tokenizer,
            label=params.label,
            cached=outcome.cached,
            steps=outcome.steps,
            metrics=metrics,
            trace=outcome.trace,
        )
        return {"result": result.model_dump(mode="json")}

    graph = StateGraph(_State)
    graph.add_node("parse", parse)
    graph.add_node("chunk_text", chunk)
    graph.add_edge(START, "parse")
    graph.add_edge("parse", "chunk_text")
    graph.add_edge("chunk_text", END)
    return graph.compile()


def chunk_lab_handler(deps: PipelineDeps) -> Any:
    async def run_chunk(ctx: RunContext) -> dict[str, Any]:
        document = await deps.documents.get(ctx.params["document_id"])
        final = await run_graph(
            build_chunk_lab_graph(deps), {"params": ctx.params, "document": document}, ctx
        )
        result: dict[str, Any] = final["result"]
        return result

    return run_chunk
