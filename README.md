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

### Phase 1: Walking skeleton, naive RAG end to end (done)

- [x] Baseline component for each stage: pypdf → recursive chunker → bge-small (FastEmbed) → Chroma → dense top-k → simple context → Groq, Gemini or Ollama → inline `[n]` citations
- [x] LangGraph ingestion graph and naive query graph, with an event bridge and per-stage output caching
- [x] Document upload and workspace documents API, sample import, golden sets, recipes, artifacts
- [x] `scripts/generate_samples.py`: synthetic finance report, HR policies & records, technical manual, 26 golden questions
- [x] Evaluation skeleton: evidence matcher, Hit@k, MRR, key-fact recall, evidence-survival funnel
- [x] Pipeline Inspector v1: upload → live ingest → ask → one panel per stage with output and timing
- [x] Demo: the naive pipeline answers the finance table question wrong (15.2% instead of 18.4%), and the funnel shows the evidence was lost at Load & Parse
- [x] Tests: 95 backend, 2 integration, 30 frontend unit, 6 Playwright end-to-end

### Phase 2: Load & Parse lab (done)

- [x] Parsers: pdfplumber, Docling (OCR toggle), RapidOCR, the vision-LLM page parser (capped page count), Office/HTML via MarkItDown or Docling
- [x] Transforms: table format, header/footer removal, figure handling
- [x] Metrics: seconds/page, element counts, tables recovered, fact-survival, hidden-text flags
- [x] UI: element boxes over the page, parsed views (Raw / Markdown / Elements / Tables), A/B diff, license and egress badges
- [x] Demo: pypdf flattens the table and few facts survive (5/8); pdfplumber and Docling keep it (7/8). The VLM reads the chart (8/8), OCR recovers the scanned page (7/7), and the hidden HR injection is flagged
- [x] Tests: 119 backend, 3 integration, 35 frontend unit, 10 Playwright end-to-end

### Phase 3: Chunking and enrichment lab (done)

- [x] All the chunkers from the catalogue: fixed (characters or tokens), sentence groups, structure-aware (hierarchical / hybrid), semantic (own code, with its distance curve), sentence window, parent–child, LLM propositions
- [x] Enrichers: breadcrumb, LLM contextual summary, hypothetical questions, as an ordered and cached list in ingest (`recipes/structured.yaml` uses one)
- [x] Diagnostics: tokens per embedder tokenizer, silent-truncation warnings, split tables, orphan headings, evidence-containment
- [x] UI: chunk overlays on text and page, histogram against the token-limit line, distance curve with threshold, `text` vs `embed_text` inspector, A/B compare
- [x] Demo: fixed 200-character windows cut the finance table mid-row (flagged, containment 5/8); structure-aware keeps it whole (7/8), with the multi-hop evidence in one chunk
- [x] Tests: 149 backend, 4 integration, 41 frontend unit, 13 Playwright end-to-end

### Phase 3.5: Compare layout and word-level page geometry (done)

- [x] Compare tabs: settings collapse to one-line A/B summaries when a comparison runs; results line up row by row (CSS subgrid); one view and page switch for both sides; chunk selection shared by text span when both sides chunk the same parsed text
- [x] Geometry index: every word on each text-layer page with its box, cached per file
- [x] Order-independent alignment of any parser's text to those words (same-text candidates chosen by spatial reading cost in a Viterbi pass; distinctive tokens act as anchors), with confidence and "not placed" / "not extracted" reporting
- [x] Page view at word level for every PDF parser: chunk tints with exact cut positions, element colours, reading-order path, words the parser missed
- [x] Demo: pypdf gets a page overlay (706/706 words placed) whose reading path zig-zags across the table; a fixed-size cut shows inside the finance table row; a fused two-column line maps to boxes in both columns
- [x] Tests: 157 backend, 4 integration, 46 frontend unit, 16 Playwright end-to-end

### Phase 4: Embedding and vector store labs (next)

- [ ] All embedders and the embedding cache, the prefix toggle, Matryoshka truncation, sparse indexes
- [ ] Chroma HNSW parameters, the exact baseline, metadata filters
- [ ] Index Lab: FAISS on a public BEIR subset downloaded on demand
- [ ] Retrieval metrics per embedder, top-k agreement between models, score distributions (why fixed thresholds don't transfer between models)
- [ ] UI: projection map with a query probe, heatmap, model cards with a "storage/cost at 10M chunks" calculator, Index Lab curves, artifact lineage graph
- [ ] Demo: switching MiniLM → bge-small → Gemini changes Hit@5; a multilingual query works only with the multilingual models

### Later phases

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

Open http://localhost:4200. The **Pipeline Inspector** is the place to start: pick a sample document, ingest it, choose a golden question and see what every stage produced. The **Load & Parse** lab compares parsers on PDFs, Word, PowerPoint, Excel and HTML files. The **Providers** page shows which model services are ready. The **Developer** page runs a simulated pipeline to check that live streaming works.

The sample PDFs and golden sets in `samples/` are committed. To regenerate them (they are deterministic):

```bash
docker compose exec api python -m scripts.generate_samples
```

Without cloud keys, answers come from local Ollama, which takes a minute or more per question on a CPU. Answers at temperature 0 are cached, so asking again is instant.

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
