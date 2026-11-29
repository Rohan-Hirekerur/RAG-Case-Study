"""Documents, samples, golden sets, recipes and artifacts over HTTP."""

from __future__ import annotations

import httpx
from fastapi import FastAPI

from app.services.documents import safe_filename
from app.settings import Settings
from app.storage.artifacts import ArtifactStore
from app.storage.db import Database
from scripts.generate_samples import generate
from tests.unit.test_ingest_components import _pdf


async def test_upload_dedupe_fetch_and_delete(client: httpx.AsyncClient) -> None:
    pdf = _pdf([["Hello world, this is a test page with text."]])
    files = {"file": ("../../reports/evil name.pdf", pdf, "application/pdf")}
    created = await client.post("/api/documents", files=files)
    assert created.status_code == 201, created.text
    doc = created.json()
    assert doc["filename"] == "evil name.pdf" and doc["page_count"] == 1

    again = await client.post("/api/documents", files={"file": ("copy.pdf", pdf)})
    assert again.json()["id"] == doc["id"]  # same bytes in the same workspace: not duplicated

    listed = (await client.get("/api/documents")).json()
    assert [d["id"] for d in listed] == [doc["id"]]
    file = await client.get(f"/api/documents/{doc['id']}/file")
    assert file.status_code == 200 and file.content == pdf
    assert file.headers["content-type"] == "application/pdf"

    assert (await client.delete(f"/api/documents/{doc['id']}")).status_code == 204
    assert (await client.get(f"/api/documents/{doc['id']}")).status_code == 404


async def test_upload_rejects_non_pdfs(client: httpx.AsyncClient) -> None:
    bad = await client.post("/api/documents", files={"file": ("x.pdf", b"<html>nope</html>")})
    assert bad.status_code == 400 and "PDF" in bad.json()["detail"]
    empty = await client.post("/api/documents", files={"file": ("x.pdf", b"")})
    assert empty.status_code == 400


async def test_samples_goldsets_and_recipes(
    client: httpx.AsyncClient, app: FastAPI, settings: Settings
) -> None:
    assert (await client.get("/api/samples")).json() == []
    generate(settings.samples_dir)
    samples = (await client.get("/api/samples")).json()
    assert {s["id"] for s in samples} == {"finance", "hr", "manual"}
    assert all(s["available"] and s["document_id"] is None for s in samples)

    imported = await client.post("/api/samples/finance/import")
    assert imported.status_code == 201
    assert imported.json()["sample_id"] == "finance"
    finance = next(s for s in (await client.get("/api/samples")).json() if s["id"] == "finance")
    assert finance["document_id"] == imported.json()["id"]
    assert (await client.post("/api/samples/nope/import")).status_code == 404

    goldset = (await client.get("/api/goldsets/finance")).json()
    assert goldset["items"][1]["id"] == "fin-02"
    assert (await client.get("/api/goldsets/nope")).status_code == 404

    recipes = (await client.get("/api/recipes")).json()
    assert recipes[0]["name"] == "naive"
    assert (await client.get("/api/recipes/missing")).status_code == 404


async def test_runs_validate_pipeline_params(client: httpx.AsyncClient) -> None:
    kinds = {k["kind"]: k["available"] for k in (await client.get("/api/run-kinds")).json()}
    assert kinds["ingest"] and kinds["query"]
    bad_slot = await client.post(
        "/api/runs",
        json={"kind": "ingest", "params": {"document_id": "d", "overrides": {"nope": {}}}},
    )
    assert bad_slot.status_code == 422
    bad_param = await client.post(
        "/api/runs",
        json={
            "kind": "ingest",
            "params": {"document_id": "d", "overrides": {"chunker": {"chunk_size": 5}}},
        },
    )
    assert bad_param.status_code == 422
    missing_recipe = await client.post(
        "/api/runs",
        json={"kind": "query", "params": {"document_id": "d", "question": "q", "recipe": "x"}},
    )
    assert missing_recipe.status_code == 404


def test_safe_filename_strips_paths_and_control_characters() -> None:
    assert safe_filename("..\\..\\a\x00b\x07.pdf") == "ab.pdf"
    assert safe_filename("   ") == "document.pdf"
    assert len(safe_filename("x" * 500 + ".pdf")) == 200


async def test_artifact_endpoint_pages_lists(client: httpx.AsyncClient, settings: Settings) -> None:
    db = Database(settings.resolved_database_url)  # same SQLite file as the running app
    store = ArtifactStore(settings.artifacts_dir, db)
    await store.put_json(key="k" * 64, kind="chunks", payload=[{"i": i} for i in range(10)])
    await db.dispose()
    page = (await client.get(f"/api/artifacts/{'k' * 64}", params={"offset": 2, "limit": 3})).json()
    assert page["total"] == 10 and page["data"] == [{"i": 2}, {"i": 3}, {"i": 4}]
    assert (await client.get("/api/artifacts/missing")).status_code == 404
