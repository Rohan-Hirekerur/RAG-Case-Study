"""Chunk diagnostics against hand-built chunks, the chunk lab run, and its endpoints."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from app.components.chunkers.fixed import FixedChunker
from app.components.chunkers.structure import StructureChunker
from app.core.documents import Chunk, ParsedDocument
from app.core.tokenizers import get_counter
from app.eval.chunk_metrics import chunk_metrics, containment, orphan_headings, split_tables
from app.eval.goldsets import GoldItem, GoldSet
from app.pipelines.chunk_lab import chunk_lab_handler, validate_chunk_lab
from app.services.workspaces import WorkspaceService
from app.settings import Settings
from app.storage.db import Database
from scripts.generate_samples import generate
from tests.unit.test_chunkers import report
from tests.unit.test_pipelines import FakeDeps, Recorder, _import_finance, deps  # noqa: F401


def span_chunk(doc: ParsedDocument, index: int, start: int, end: int, **kw: Any) -> Chunk:
    text = doc.canonical_text[start:end]
    return Chunk(
        id=f"chunk-{index:05d}", index=index, text=kw.get("text", text),
        embed_text=kw.get("embed_text", text), start=start, end=end, pages=[1],
        meta=kw.get("meta", {}),
    )  # fmt: skip


GOLD = GoldSet(
    id="acme",
    title="Acme",
    domain="finance",
    document="acme-annual-report.pdf",
    description="",
    items=[
        GoldItem(
            id="q1", question="Cloud margin?", type="table", reference_answer="18.4%",
            evidence=["| Cloud Services | 412.6 | 18.4% |"],
        ),
        GoldItem(
            id="q2", question="Revenue and margin?", type="multi_hop", reference_answer="",
            evidence=["Revenue was $1,284.6 million, up 9.2%", "Margin improved to 14.2%"],
        ),
        GoldItem(
            id="q3", question="Missing?", type="factoid", reference_answer="",
            evidence=["A sentence the parser lost completely somewhere"],
        ),
    ],
)  # fmt: skip


def test_split_table_flags_mid_row_cuts_and_headless_pieces() -> None:
    doc = report()
    table = next(e for e in doc.elements if e.type == "table")
    middle = doc.canonical_text.index("Cloud Services") + 5  # inside a row
    chunks = [span_chunk(doc, 0, 0, middle), span_chunk(doc, 1, middle, len(doc.canonical_text))]
    count, tables = split_tables(doc, chunks)
    assert count == 1 and len(tables) == 1
    assert tables[0].cut_mid_row and tables[0].rows_without_header == ["chunk-00001"]
    assert tables[0].page == table.page

    whole = [span_chunk(doc, 0, 0, len(doc.canonical_text))]
    assert split_tables(doc, whole) == (1, [])


def test_structure_chunker_never_cuts_rows_even_when_splitting(settings: Settings) -> None:
    doc = report()
    params = {"tokenizer": "gemini", "max_tokens": 40}
    chunks = StructureChunker(StructureChunker.parse_params(params), settings).chunk(doc)
    _, tables = split_tables(doc, chunks)
    assert tables and not tables[0].defective  # split between rows, header repeated


def test_orphan_heading_is_a_chunk_ending_with_a_heading() -> None:
    doc = report()
    heading_end = doc.canonical_text.index("Segment performance") + len("Segment performance")
    chunks = [
        span_chunk(doc, 0, 0, heading_end),
        span_chunk(doc, 1, heading_end, len(doc.canonical_text)),
    ]
    orphans = orphan_headings(doc, chunks)
    assert [(o.chunk_id, o.heading) for o in orphans] == [("chunk-00000", "Segment performance")]


def test_containment_separates_parse_losses_and_checks_multi_evidence() -> None:
    doc = report()
    split_at = doc.canonical_text.index("Margin improved")
    chunks = [
        span_chunk(doc, 0, 0, split_at),
        span_chunk(doc, 1, split_at, len(doc.canonical_text)),
    ]
    result = containment(doc, chunks, GOLD)
    assert (result.found, result.total, result.in_parse) == (3, 4, 3)
    assert result.rate == 0.75 and result.rate_of_parsed == 1.0
    lost = next(i for i in result.items if i.item_id == "q3")
    assert not lost.in_parse and not lost.contained
    (multi,) = result.multi_evidence
    assert multi.item_id == "q2" and not multi.together

    together = containment(doc, [span_chunk(doc, 0, 0, len(doc.canonical_text))], GOLD)
    assert together.multi_evidence[0].together and together.found == 3


def test_metrics_report_truncation_coverage_and_flags(settings: Settings) -> None:
    doc = report()
    long_text = "word " * 2500  # about 3,100 approximate tokens, over Gemini's 2,048
    chunks = [
        span_chunk(doc, 0, 0, 40, embed_text=long_text),
        span_chunk(doc, 1, 30, len(doc.canonical_text)),
    ]
    metrics = chunk_metrics(doc, chunks, get_counter("gemini"), goldset=GOLD)
    (cut,) = metrics.tokens.truncated
    assert cut.chunk_id == "chunk-00000" and cut.lost_chars == len(long_text) - 2048 * 4
    assert metrics.coverage == 1.0 and metrics.overlap_chars > 0
    assert {f.kind for f in metrics.flags} == {"truncation"}  # chunk 1 holds all the evidence
    assert metrics.unique_texts == 2 and metrics.count == 2


def test_fixed_windows_cut_the_table_and_lose_containment(settings: Settings) -> None:
    doc = report()
    fixed = FixedChunker(FixedChunker.parse_params({"size": 60}), settings).chunk(doc)
    structure = StructureChunker(
        StructureChunker.parse_params({"tokenizer": "gemini"}), settings
    ).chunk(doc)
    counter = get_counter("gemini")
    small, smart = (chunk_metrics(doc, c, counter, goldset=GOLD) for c in (fixed, structure))
    assert any(t.cut_mid_row for t in small.split_tables) and not smart.split_tables
    assert small.containment and smart.containment
    assert smart.containment.found > small.containment.found


async def test_chunk_run_measures_and_caches(deps: FakeDeps, db: Database) -> None:  # noqa: F811
    await WorkspaceService(db).ensure_default()
    doc_id = await _import_finance(deps)
    validate = validate_chunk_lab(deps)
    params = validate(
        {
            "document_id": doc_id,
            "chunker": {"id": "chunker.fixed", "params": {"size": 200}},
            "tokenizer": "gemini",
            "label": "A",
        }
    )
    assert params["parser"]["id"] == "parser.pdfplumber"
    assert params["chunker"]["params"]["overlap"] == 0  # defaults filled in
    ctx = Recorder(params)
    result = await chunk_lab_handler(deps)(ctx)
    assert [s for t, s, _ in ctx.events if t == "stage.started"] == ["load-parse", "chunk"]
    metrics = result["metrics"]
    assert metrics["containment"]["total"] == 8 and metrics["containment"]["in_parse"] == 7
    assert any(t["cut_mid_row"] for t in metrics["split_tables"])
    assert result["key"] == result["chunk_key"] and not result["cached"]

    again = Recorder(params)
    cached = await chunk_lab_handler(deps)(again)
    assert cached["cached"] and cached["metrics"]["count"] == metrics["count"]

    with pytest.raises(Exception, match="not a chunker"):
        validate({"document_id": doc_id, "chunker": {"id": "parser.pypdf"}})
    with pytest.raises(Exception, match="not an enricher"):
        validate({"document_id": doc_id, "enrichers": [{"id": "chunker.fixed"}]})


async def test_chunk_endpoints(client: httpx.AsyncClient, settings: Settings) -> None:
    generate(settings.samples_dir)
    doc_id = (await client.post("/api/samples/manual/import")).json()["id"]
    tokenizers = (await client.get("/api/tokenizers")).json()
    assert {t["id"] for t in tokenizers} >= {"bge-small", "minilm", "gemini"}
    assert (await client.get("/api/chunks/nope")).status_code == 404

    run: dict[str, Any] = (
        await client.post(
            "/api/runs",
            json={
                "kind": "chunk",
                "params": {
                    "document_id": doc_id,
                    "parser": {"id": "parser.pypdf"},
                    "chunker": {"id": "chunker.sentence"},
                    "enrichers": [{"id": "enricher.breadcrumb"}],
                    "tokenizer": "gemini",
                },
            },
        )
    ).json()
    for _ in range(100):
        info = (await client.get(f"/api/runs/{run['id']}")).json()
        if info["status"] in ("completed", "failed"):
            break
        await asyncio.sleep(0.05)
    assert info["status"] == "completed", info.get("error")
    result = (await client.get(f"/api/runs/{run['id']}/chunk-result")).json()
    assert result["enrichers"] == ["enricher.breadcrumb"] and result["key"] != result["chunk_key"]
    chunks = (await client.get(f"/api/chunks/{result['key']}")).json()
    assert len(chunks) == result["metrics"]["count"]
    assert chunks[0]["embed_text"] != chunks[0]["text"]  # breadcrumb added to embed_text only
