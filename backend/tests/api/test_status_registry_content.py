import httpx


async def test_health(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/health")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


async def test_status_reports_each_dependency(client: httpx.AsyncClient) -> None:
    body = (await client.get("/api/status")).json()
    checks = {check["name"]: check for check in body["checks"]}
    assert checks["database"]["ok"] is True
    # The test settings point Chroma and Ollama at an unroutable port.
    assert checks["chroma"]["ok"] is False and checks["ollama"]["ok"] is False
    assert body["components"] >= 1 and body["privacy_mode"] is False


async def test_registry_lists_components_with_schema_and_defaults(
    client: httpx.AsyncClient,
) -> None:
    components = (await client.get("/api/registry")).json()
    ticker = next(c for c in components if c["meta"]["id"] == "demo.ticker")
    assert ticker["availability"]["available"] is True
    assert ticker["defaults"]["stages"] == 4
    stages = ticker["params_schema"]["properties"]["stages"]
    assert (stages["minimum"], stages["maximum"]) == (1, 12)
    assert ticker["params_schema"]["properties"]["mode"]["enum"] == ["steady", "jittery"]

    filtered = (await client.get("/api/registry", params={"stage": "parser"})).json()
    parsers = {c["meta"]["id"]: c for c in filtered}
    assert {"parser.pypdf", "parser.pdfplumber", "parser.docling", "parser.rapidocr"} <= set(
        parsers
    )
    assert parsers["parser.pypdf"]["formats"] == ["pdf"]
    assert "docx" in parsers["parser.markitdown"]["formats"]
    assert (await client.get("/api/registry", params={"stage": "bogus"})).status_code == 422
    assert (await client.get("/api/registry/demo.ticker")).json()["meta"]["name"] == "Demo ticker"
    assert (await client.get("/api/registry/parser.nope")).status_code == 404


async def test_content_endpoints(client: httpx.AsyncClient) -> None:
    index = (await client.get("/api/content")).json()
    assert [entry["path"] for entry in index] == ["home", "stages/chunk"]
    doc = (await client.get("/api/content/stages/chunk")).json()
    assert doc["title"] == "Chunking" and "Body text." in doc["body"]
    assert (await client.get("/api/content/stages/missing")).status_code == 404
    assert (await client.get("/api/content/..%2F..%2Fetc%2Fpasswd")).status_code == 404


async def test_workspaces(client: httpx.AsyncClient) -> None:
    initial = (await client.get("/api/workspaces")).json()
    assert [w["id"] for w in initial] == ["ws_default"]
    created = await client.post("/api/workspaces", json={"name": "Finance demo"})
    assert created.status_code == 201 and created.json()["id"].startswith("ws_")
    assert len((await client.get("/api/workspaces")).json()) == 2
    assert (await client.post("/api/workspaces", json={"name": ""})).status_code == 422


async def test_providers_endpoints(client: httpx.AsyncClient) -> None:
    providers = {p["id"]: p for p in (await client.get("/api/providers")).json()}
    assert providers["groq"]["state"] == "not_configured"
    assert providers["ollama"]["state"] == "unreachable"  # unroutable port in tests
    assert providers["gemini"]["usage_today"]["requests"] == 0

    result = (await client.post("/api/providers/groq/test", json={})).json()
    assert result["ok"] is False and "GROQ_API_KEY" in result["error"]
    assert (await client.get("/api/providers/nope")).status_code == 404
