import asyncio
import json
from typing import Any

import httpx

FAST_DEMO = {"stages": 2, "steps_per_stage": 1, "delay_ms": 50, "stream_tokens": True}


async def _events(client: httpx.AsyncClient, run_id: str, **headers: str) -> list[dict[str, Any]]:
    """Read a run's SSE stream to the end and return the decoded events."""
    events = []
    async with client.stream("GET", f"/api/runs/{run_id}/events", headers=headers) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        async for line in response.aiter_lines():
            if line.startswith("data:"):
                events.append(json.loads(line.removeprefix("data:").strip()))
    return events


async def _wait_finished(client: httpx.AsyncClient, run_id: str) -> dict[str, Any]:
    for _ in range(200):
        run = (await client.get(f"/api/runs/{run_id}")).json()
        if run["status"] in ("completed", "failed", "cancelled"):
            return run
        await asyncio.sleep(0.05)
    raise AssertionError("run did not finish")


async def test_demo_run_streams_ordered_events_then_completes(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/runs", json={"kind": "demo", "params": FAST_DEMO})
    assert response.status_code == 202
    run_id = response.json()["id"]

    events = await _events(client, run_id)
    types = [e["type"] for e in events]
    assert types[0] == "run.started" and types[-1] == "run.completed"
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    started_stages = [e["stage"] for e in events if e["type"] == "stage.started"]
    assert started_stages == ["load-parse", "chunk"]
    tokens = "".join(e["data"]["text"] for e in events if e["type"] == "llm.token")
    assert tokens.startswith("This is a simulated answer")

    run = await _wait_finished(client, run_id)
    assert run["status"] == "completed" and run["result"]["stages"] == ["load-parse", "chunk"]

    # Reconnecting with Last-Event-ID replays only what came after it.
    replay = await _events(client, run_id, **{"Last-Event-ID": "3"})
    assert [e["seq"] for e in replay] == list(range(4, len(events) + 1))


async def test_failed_run_reports_the_error(client: httpx.AsyncClient) -> None:
    params = {**FAST_DEMO, "fail_at_stage": 1, "stream_tokens": False}
    run_id = (await client.post("/api/runs", json={"kind": "demo", "params": params})).json()["id"]
    events = await _events(client, run_id)
    assert events[-1]["type"] == "run.failed"
    assert "Simulated failure at stage 1" in events[-1]["data"]["error"]
    run = await _wait_finished(client, run_id)
    assert run["status"] == "failed" and "Simulated failure" in run["error"]


async def test_cancel_stops_a_running_run(client: httpx.AsyncClient) -> None:
    params = {"stages": 12, "steps_per_stage": 10, "delay_ms": 2000}
    run_id = (await client.post("/api/runs", json={"kind": "demo", "params": params})).json()["id"]
    await asyncio.sleep(0.1)
    cancelled = await client.post(f"/api/runs/{run_id}/cancel")
    assert cancelled.json() == {"cancelled": True}
    run = await _wait_finished(client, run_id)
    assert run["status"] == "cancelled"
    assert (await _events(client, run_id))[-1]["type"] == "run.cancelled"
    assert (await client.post(f"/api/runs/{run_id}/cancel")).json() == {"cancelled": False}


async def test_invalid_requests_are_rejected(client: httpx.AsyncClient) -> None:
    unavailable = await client.post("/api/runs", json={"kind": "embed"})
    assert unavailable.status_code == 400 and "Phase 4" in unavailable.json()["detail"]
    missing_document = await client.post("/api/runs", json={"kind": "parse", "params": {}})
    assert missing_document.status_code == 422
    invalid = await client.post("/api/runs", json={"kind": "demo", "params": {"stages": 99}})
    assert invalid.status_code == 422
    unknown_param = await client.post("/api/runs", json={"kind": "demo", "params": {"nope": 1}})
    assert unknown_param.status_code == 422
    assert (await client.get("/api/runs/run_missing")).status_code == 404
    assert (await client.get("/api/runs/run_missing/events")).status_code == 404


async def test_run_kinds_and_listing(client: httpx.AsyncClient) -> None:
    kinds = {k["kind"]: k for k in (await client.get("/api/run-kinds")).json()}
    assert kinds["demo"]["available"] is True and kinds["eval"]["available"] is False
    run_id = (await client.post("/api/runs", json={"kind": "demo", "params": FAST_DEMO})).json()[
        "id"
    ]
    await _wait_finished(client, run_id)
    listed = (await client.get("/api/runs", params={"limit": 5})).json()
    assert listed[0]["id"] == run_id
