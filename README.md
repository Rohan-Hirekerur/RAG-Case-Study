# RAG Playground

An interactive case study of Retrieval-Augmented Generation. You upload a document, ask a question, and see what the system perceives at every stage. You can swap the algorithm used at each stage and measure how the results change.

The case-study text (what each algorithm does, its trade-offs, and enterprise examples) lives in [`content/`](content/) and is shown in each stage's **Learn** tab.

- Architecture and full roadmap: [`docs/architecture.md`](docs/architecture.md)
- Design decisions: [`docs/adr/`](docs/adr/)
- What changed and when: [`CHANGELOG.md`](CHANGELOG.md)
- How work is resumed and tracked across sessions: [`CLAUDE.md`](CLAUDE.md)

## Progress

This checklist and the changelog are updated, and committed, at the end of every phase.

### Phase 0: Foundations (done)

- [x] Monorepo, `.env.example`, Docker Compose (API + Chroma 1.5.9), four ADRs
- [x] Backend in a Linux container: FastAPI, settings, logging, SQLite + Alembic migrations
- [x] Content-keyed artifact store for stage outputs
- [x] Self-describing component registry, `GET /api/registry`, contract test for every component
- [x] Runs with server-sent event streams: replay on reconnect, cancellation, demo run
- [x] Provider catalogue (11 providers): live model discovery, a one-token test, daily usage counters, rate limiter, response and embedding caches
- [x] `scripts/smoke_providers.py` checks providers and curated model IDs
- [x] Angular 22 shell: pipeline strip, sidenav, a route for every mode, status indicator, generated API types
- [x] Schema-driven settings form, Markdown Learn tabs, Providers page, Developer page with a live demo run
- [x] First-draft Learn content: overview plus all 12 stages
- [x] Tests: 51 backend, 1 Ollama integration, 25 frontend unit, 4 Playwright end-to-end

### Phase 1: Walking skeleton, naive RAG end to end (next)

- [x] Baseline component for each stage: pypdf → recursive chunker → bge-small → Chroma → dense top-k → simple context → Groq, Gemini or Ollama → inline `[n]` citations
- [x] LangGraph ingestion graph and naive query graph, with an event bridge and output caching
- [x] Document upload and workspace documents API
- [x] `scripts/generate_samples.py`: synthetic finance report, HR policies & records, technical manual, each with a golden set
- [x] Evaluation skeleton: evidence matcher, Hit@k, MRR
- [x] Pipeline Inspector v1: upload → live ingest → ask → one panel per stage with output and timing
- [ ] Demo: the naive pipeline gets a table question wrong (this sets up Phase 2)

### Later phases

- [ ] 2: Load & Parse lab
- [ ] 3: Chunking and enrichment lab
- [ ] 4: Embedding and vector store labs
- [ ] 5: Query transformation and retrieval labs
- [ ] 6: Reranking and context-building labs
- [ ] 7: Generation (choice of LLM) and citation labs
- [ ] 8: Guardrails and governance
- [ ] 9: Evaluation and experiments
- [ ] 10: Agentic RAG architectures and full-pipeline comparison
- [ ] 11: GraphRAG
- [ ] 12: Story mode, content completion and hardening

### Before you continue

- [ ] Optional: add free keys (Groq, Google AI Studio, OpenRouter) to `.env`, then run `docker compose up -d`
- [ ] Before Phase 4: `ollama pull nomic-embed-text`

## Prerequisites

- **Docker Desktop**, with at least 8 GB of memory (Settings → Resources). The backend runs only in a container; see [ADR 0002](docs/adr/0002-backend-in-a-container.md).
- **Node.js 22.22+, 24.15+ or 26+**, for the Angular frontend.
- **Ollama** (optional), for local models. The default local model is `gemma4:e4b`.
- **API keys** (optional) for free cloud tiers. Copy `.env.example` to `.env` and fill in only the keys you have. The app works without any keys, using local models.

## Run it

```bash
cp .env.example .env              # then add any keys you have
docker compose up -d --build      # API on :8000, Chroma on :8001
cd frontend && npm install && npm start
```

Open http://localhost:4200. The **Providers** page shows which model services are ready. The **Developer** page runs a simulated pipeline to check that live streaming works.

After editing `.env`, run `docker compose up -d` again so the API picks up the keys.

## Tests

```bash
# Backend (inside the container)
docker compose exec api pytest                      # unit and API tests
docker compose exec api pytest -m integration       # uses the real Ollama on your Mac
docker compose exec api sh -c "ruff check . && mypy app scripts"
docker compose exec api python -m scripts.smoke_providers   # add --ping to test each key

# Frontend
cd frontend
npm run test:ci            # unit tests (Vitest)
npx playwright test        # end-to-end tests (needs the backend running)
npm run gen:api            # regenerate API types after backend model changes
```

## Repository layout

```
backend/     FastAPI app (app/), Alembic migrations, scripts/, tests/
frontend/    Angular 22 app (src/app: core/, shared/, features/), e2e/
content/     Case-study Markdown: content/home.md, content/stages/*.md
docs/        Architecture, roadmap and ADRs
samples/     Sample documents and golden question sets (Phase 1)
recipes/     Saved pipeline configurations (Phase 1)
```
