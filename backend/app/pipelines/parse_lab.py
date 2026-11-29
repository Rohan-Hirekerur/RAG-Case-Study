"""The Load & Parse lab run: one parser plus transforms on one document, with lab metrics."""

from __future__ import annotations

from typing import Any, TypedDict

import anyio
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import InvalidConfigError, Slot, normalize_transform
from app.core.events import EventType
from app.eval.goldsets import load_goldsets
from app.eval.hidden_text import HiddenTextFlag, scan_hidden_text
from app.eval.parse_metrics import ParseMetrics, parse_metrics
from app.pipelines.bridge import emit, emit_metric, run_graph, stage
from app.pipelines.deps import PipelineDeps
from app.pipelines.parsing import parse_document
from app.pipelines.summaries import parse_summary
from app.registry import Stage
from app.runs.manager import RunContext
from app.services.documents import DocumentInfo, DocumentService
from app.storage.artifacts import ArtifactStore

HIDDEN_TEXT_VERSION = "1"


class ParseLabParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    parser: Slot = Slot(id="parser.pypdf")
    transforms: list[Slot] = Field(default_factory=list)
    label: str = Field("", max_length=20, description="Shown in the UI, e.g. 'A' or 'B'")


def validate_parse_lab(deps: PipelineDeps) -> Any:
    def validate(raw: dict[str, Any]) -> dict[str, Any]:
        params = ParseLabParams.model_validate(raw)
        cls = deps.registry.get(params.parser.id)
        if cls.meta.stage is not Stage.PARSER:
            raise InvalidConfigError(f"'{params.parser.id}' is not a parser")
        params.parser = Slot(
            id=params.parser.id,
            params=cls.parse_params(params.parser.params).model_dump(mode="json"),
        )
        params.transforms = [normalize_transform(t, deps.registry) for t in params.transforms]
        return params.model_dump(mode="json")

    return validate


async def hidden_text_flags(
    artifacts: ArtifactStore, documents: DocumentService, document: DocumentInfo
) -> list[HiddenTextFlag]:
    """Scan once per file; the result is cached by the file's hash."""
    key = artifacts.make_key(
        kind="hidden_text",
        component_id="scan.hidden_text",
        params={},
        upstream_key=document.sha256,
        version=HIDDEN_TEXT_VERSION,
    )
    if await artifacts.exists(key):
        return [HiddenTextFlag.model_validate(f) for f in await artifacts.get_json(key)]
    data = await documents.read_bytes(document.id)
    flags = await anyio.to_thread.run_sync(scan_hidden_text, data)
    await artifacts.put_json(
        key=key,
        kind="hidden_text",
        payload=flags,
        component_id="scan.hidden_text",
        upstream_key=document.sha256,
        params={},
        meta={"flags": len(flags)},
    )
    return flags


class ParseLabResult(BaseModel):
    """What a parse run returns (its ``result``) and what the lab UI renders."""

    document_id: str
    key: str = Field(description="Artifact key of the final parsed document: GET /parsed/{key}")
    parser: str
    transforms: list[str] = Field(default_factory=list)
    label: str = ""
    cached: bool = False
    steps: list[dict[str, Any]] = Field(default_factory=list)
    metrics: ParseMetrics


class _State(TypedDict, total=False):
    params: dict[str, Any]
    document: DocumentInfo
    result: dict[str, Any]


def build_parse_lab_graph(deps: PipelineDeps) -> CompiledStateGraph[Any, Any, Any, Any]:
    async def parse(state: _State) -> dict[str, Any]:
        params = ParseLabParams.model_validate(state["params"])
        document = state["document"]
        async with stage(
            "load-parse",
            component=params.parser.id,
            transforms=[t.id for t in params.transforms],
            label=params.label,
        ) as timer:
            outcome = await parse_document(
                deps,
                document_id=document.id,
                filename=document.filename,
                sha256=document.sha256,
                parser_slot=params.parser,
                transforms=params.transforms,
            )
            timer.cached = outcome.cached
            goldset = (
                load_goldsets(deps.settings.samples_dir).get(document.sample_id)
                if document.sample_id
                else None
            )
            metrics = parse_metrics(
                outcome.document,
                goldset=goldset,
                hidden=await hidden_text_flags(deps.artifacts, deps.documents, document),
            )
            summary = parse_summary(outcome.document, outcome.key, outcome.cached)
            emit(
                EventType.STAGE_ARTIFACT,
                "load-parse",
                {
                    **summary,
                    "label": params.label,
                    "transforms": [t.id for t in params.transforms],
                    "steps": outcome.steps,
                    "metrics": metrics.model_dump(mode="json"),
                },
            )
            emit_metric("load-parse", "pages", metrics.pages)
            emit_metric("load-parse", "seconds_per_page", metrics.seconds_per_page, "s")
            emit_metric("load-parse", "elements", len(outcome.document.elements))
            emit_metric("load-parse", "tables", metrics.tables)
            if metrics.fact_survival:
                emit_metric("load-parse", "fact_survival", metrics.fact_survival.rate)
            leaked = sum(h.in_output for h in metrics.hidden_text)
            emit_metric("load-parse", "hidden_text_passed_on", leaked)
        result = ParseLabResult(
            document_id=document.id,
            key=outcome.key,
            parser=params.parser.id,
            transforms=[t.id for t in params.transforms],
            label=params.label,
            cached=outcome.cached,
            steps=outcome.steps,
            metrics=metrics,
        )
        return {"result": result.model_dump(mode="json")}

    graph = StateGraph(_State)
    graph.add_node("parse", parse)
    graph.add_edge(START, "parse")
    graph.add_edge("parse", END)
    return graph.compile()


def parse_lab_handler(deps: PipelineDeps) -> Any:
    async def run_parse(ctx: RunContext) -> dict[str, Any]:
        document = await deps.documents.get(ctx.params["document_id"])
        final = await run_graph(
            build_parse_lab_graph(deps), {"params": ctx.params, "document": document}, ctx
        )
        result: dict[str, Any] = final["result"]
        return result

    return run_parse
