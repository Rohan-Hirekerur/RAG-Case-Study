"""Ingest and query graphs end to end with fakes: no model download, no Chroma, no LLM."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.components.base import Embedder, VectorStore
from app.core.config import PipelineConfig, Slot, normalize_config
from app.core.events import EventType
from app.llm.cache import EmbeddingCache, ResponseCache, SqliteCache
from app.llm.catalog import ProviderCatalog
from app.llm.gateway import LLMGateway
from app.llm.rate_limit import ProviderRateLimiter
from app.llm.usage import UsageStore
from app.pipelines.deps import PipelineDeps
from app.pipelines.runs import (
    IngestRequiredError,
    ingest_handler,
    make_validators,
    query_handler,
)
from app.registry import Component, registry
from app.runs.handlers import LAB_STAGES
from app.runs.manager import RunContext
from app.services.documents import DocumentService
from app.settings import Settings
from app.storage.artifacts import ArtifactStore
from app.storage.db import Database
from scripts.generate_samples import generate
from tests.unit.test_gateway import FakeFactory
from tests.unit.test_ingest_components import CountingEmbedder
from tests.unit.test_query_components import MemoryStore


class Recorder(RunContext):
    def __init__(self, params: dict[str, Any]) -> None:
        self.run_id = "run_test"
        self.params = params
        self.events: list[tuple[str, str | None, dict[str, Any]]] = []

    async def emit(
        self, type_: EventType, stage: str | None = None, data: dict[str, Any] | None = None
    ) -> None:
        self.events.append((type_.value, stage, data or {}))

    def of(self, type_: str, stage: str | None = None) -> list[dict[str, Any]]:
        return [d for t, s, d in self.events if t == type_ and (stage is None or s == stage)]


class FakeDeps(PipelineDeps):
    """Real artifacts and documents; fake embedder, vector store and chat model."""

    store: MemoryStore

    def create(self, slot: Slot, expected: type[Any]) -> Any:
        if expected is Embedder:
            return CountingEmbedder(self.settings)
        if expected is VectorStore:
            return self.store
        component: Component = super().create(slot, expected)
        return component


@pytest.fixture
async def deps(settings: Settings, db: Database, catalog: ProviderCatalog, tmp_path: Path) -> Any:
    registry.discover("app.components")
    generate(settings.samples_dir)
    sqlite = SqliteCache(tmp_path / "cache.sqlite")
    await sqlite.open()
    usage = UsageStore(db)
    gateway = LLMGateway(
        settings,
        catalog,
        ProviderRateLimiter(catalog, usage),
        usage,
        ResponseCache(sqlite),
        FakeFactory("The Cloud Services margin was 14.2% [1]."),
    )
    fake = FakeDeps(
        settings=settings,
        registry=registry,
        artifacts=ArtifactStore(settings.artifacts_dir, db),
        documents=DocumentService(db, settings),
        embedding_cache=EmbeddingCache(sqlite),
        gateway=gateway,
    )
    fake.store = MemoryStore(settings)
    yield fake
    await sqlite.close()


async def _import_finance(deps: PipelineDeps) -> str:
    path = deps.settings.samples_dir / "documents" / "halcyon-annual-report-2025.pdf"
    doc = await deps.documents.add(
        workspace_id="ws_default", filename=path.name, data=path.read_bytes(),
        meta={"sample_id": "finance"},
    )  # fmt: skip
    return doc.id


async def test_ingest_emits_four_stages_then_caches_everything(
    deps: FakeDeps, db: Database
) -> None:
    from app.services.workspaces import WorkspaceService

    await WorkspaceService(db).ensure_default()
    doc_id = await _import_finance(deps)
    validate_ingest, _ = make_validators(deps)
    params = validate_ingest({"document_id": doc_id})
    assert params["config"]["ingest"]["chunker"]["params"]["chunk_size"] == 800

    first = Recorder(params)
    result = await ingest_handler(deps)(first)
    assert [d for t, s, d in first.events if t == "stage.completed"] and result["chunks"] > 3
    assert [s for t, s, _ in first.events if t == "stage.started"] == LAB_STAGES[:4]
    assert all(not d["cached"] for d in first.of("stage.completed"))
    chunk_art = first.of("stage.artifact", "chunk")[0]
    assert chunk_art["count"] == result["chunks"] and chunk_art["chunks"][0]["text"]

    second = Recorder(params)
    await ingest_handler(deps)(second)
    assert all(d["cached"] for d in second.of("stage.completed"))
    assert len(deps.store.rows[result["collection"]]) == result["chunks"]  # not duplicated

    info = await deps.documents.get(doc_id)
    assert info.last_ingest and info.last_ingest.collection == result["collection"]


async def test_query_runs_all_query_stages_and_scores_a_golden_question(
    deps: FakeDeps, db: Database
) -> None:
    from app.services.workspaces import WorkspaceService

    await WorkspaceService(db).ensure_default()
    doc_id = await _import_finance(deps)
    validate_ingest, validate_query = make_validators(deps)
    await ingest_handler(deps)(Recorder(validate_ingest({"document_id": doc_id})))

    question = "What was the operating margin of the Cloud Services segment in FY2025?"
    ctx = Recorder(validate_query({"document_id": doc_id, "question": f"  {question} "}))
    result = await query_handler(deps)(ctx)

    assert [s for t, s, _ in ctx.events if t == "stage.started"] == LAB_STAGES[4:]
    skipped = {s for t, s, d in ctx.events if t == "stage.completed" and d.get("skipped")}
    assert skipped == {"query-transform", "rerank", "guardrails"}
    assert "".join(d["text"] for d in ctx.of("llm.token")) == result["answer"]
    assert result["gold_item_id"] == "fin-02"  # matched from the question text

    evaluation = ctx.of("stage.artifact", "evaluate")[0]
    funnel = {f["stage"]: (f["found"], f["total"]) for f in evaluation["funnel"]}
    assert funnel["load-parse"] == (0, 1)  # pypdf scrambles the table: the Phase 2 hook
    assert evaluation["lost_at"] == "load-parse"
    assert evaluation["hit_at_k"] == 0.0 and evaluation["key_fact_recall"] == 0.0
    context = ctx.of("stage.artifact", "context")[0]
    assert context["messages"][0]["role"] == "system" and context["items"]


async def test_query_requires_ingest_and_validates_params(deps: FakeDeps, db: Database) -> None:
    from app.services.workspaces import WorkspaceService

    await WorkspaceService(db).ensure_default()
    doc_id = await _import_finance(deps)
    _, validate_query = make_validators(deps)
    with pytest.raises(IngestRequiredError):
        await query_handler(deps)(
            Recorder(validate_query({"document_id": doc_id, "question": "q"}))
        )
    with pytest.raises(ValueError):
        validate_query({"document_id": doc_id, "question": ""})
    with pytest.raises(ValueError, match="Unknown slot"):
        validate_query({"document_id": doc_id, "question": "q", "overrides": {"nope": {}}})


def test_normalize_config_fills_defaults_and_checks_stages() -> None:
    registry.discover("app.components")
    config = normalize_config(PipelineConfig(), registry)
    assert config.query.retriever.params == {"top_k": 5, "min_score": None}
    bad = PipelineConfig()
    bad.ingest.parser = Slot(id="chunker.recursive")
    with pytest.raises(ValueError, match="needs a parser"):
        normalize_config(bad, registry)


async def test_ingest_applies_enrichers_and_chains_their_cache_keys(
    deps: FakeDeps, db: Database
) -> None:
    import shutil

    from app.pipelines.chunking import load_chunks
    from app.pipelines.deps import ingest_keys
    from app.services.workspaces import WorkspaceService

    await WorkspaceService(db).ensure_default()
    deps.settings.recipes_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(
        Path(__file__).parents[3] / "recipes" / "structured.yaml", deps.settings.recipes_dir
    )
    doc_id = await _import_finance(deps)
    validate_ingest, _ = make_validators(deps)
    params = validate_ingest({"document_id": doc_id, "recipe": "structured"})
    params["config"]["ingest"]["chunker"]["params"]["tokenizer"] = "gemini"  # no download

    recorder = Recorder(params)
    result = await ingest_handler(deps)(recorder)
    config = PipelineConfig.model_validate(params["config"])
    info = await deps.documents.get(doc_id)
    keys = ingest_keys(deps, info.sha256, config.ingest)
    assert keys.enrich and keys.chunked == keys.enrich[-1] == result["keys"]["chunked"]
    chunks = await load_chunks(deps, keys.chunked)
    table = next(c for c in chunks if "Cloud Services | 412.6" in c.text)
    assert table.embed_text.startswith("Halcyon Ridge Industries plc > Segment performance")
    assert not table.text.startswith("Halcyon")  # the LLM text is unchanged
    steps = recorder.of("stage.artifact", "chunk")[0]["steps"]
    assert [s["component"] for s in steps] == ["chunker.structure", "enricher.breadcrumb"]
