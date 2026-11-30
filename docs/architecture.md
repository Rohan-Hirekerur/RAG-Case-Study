# RAG Playground — Architecture and roadmap

> The approved design for the playground (29 November 2026). Decisions that change later are recorded as ADRs in [adr/](adr/); this document is updated when a phase changes the design.

## 1. Context

**Goal.** An interactive case study, not a static document. A user uploads a document and asks a question. They then see what the system "perceives" at every RAG stage, swap the algorithm used at each stage, and watch the evaluation metrics change. Each stage carries written explanations: how each algorithm works, its pros and cons, and what goes wrong for an enterprise that picks the wrong one.

**Starting point (checked 2026-11-29)**
- The project folder is empty and is not a git repo, so this is a greenfield monorepo.
- The machine is an Intel i7-9750H (x86_64) with 16 GB RAM and no usable GPU.
- **Blocking constraint:** the latest `torch` (2.15), `onnxruntime` (1.32) and `pymupdf` (2.2) publish **no macOS x86_64 wheels**, so the ML backend cannot run natively here. **Decision: the backend runs in a Linux container** (Docker 29.7 is installed but the daemon is currently stopped). The frontend runs natively.
- Ollama 0.40.17 is running on the host with `gemma4:e4b` and `gemma4:12b-it-qat`. These give a local "private mode" LLM, but on CPU only, so expect roughly 5–10 tokens/s for e4b. Free cloud tiers are therefore the default for interactive speed.
- Node 26.7 meets Angular 22.3's engine requirement (`>=26`). uv 0.12.5 is installed.
- Free tiers as of Nov 2026 (re-check in Phase 0):
  - **LLMs:**
    - Groq: about 30 requests/min and 1K requests/day.
    - Gemini Flash: free tier, but prompts may be used to improve Google's products.
    - OpenRouter `:free` models: 20 requests/min; 50 requests/day, or 1K/day after buying at least $10 of credit.
    - Cerebras and Mistral are no longer reliably free, so they become optional adapters.
  - **Embeddings and rerankers:**
    - Voyage: 200M free tokens for embeddings and another 200M for reranking.
    - Jina: 10M tokens shared across embeddings and reranking.
    - Gemini embeddings: free tier.
    - Cohere: trial key with about 1K calls/month, non-commercial use only.

## 2. Product shape (what users see)

Four modes share one workspace, which holds the documents and saved pipeline "recipes":

1. **Pipeline Inspector.** The user uploads a document, picks a recipe and asks a question. A stepper then shows the intermediate output of every stage for *that* question, with timings: parsed text, matching chunks, vectors, candidates, the reranked list, the final prompt, the answer with citations, guard decisions and metrics. It is a step-through debugger for RAG.
2. **Stage Labs (12 of them).** Each stage has three tabs:
   - **Learn:** the concept, plus one card per algorithm covering how it works, pros, cons, when to use it, and an enterprise example.
   - **Playground:** configure an algorithm through an auto-generated form, run it, and see a visualization specific to that stage.
   - **Compare:** A/B side-by-side runs with metric deltas.
3. **Experiments.** Golden question sets, configuration grids and ablations, a leaderboard, and a **failure-attribution funnel** that shows where the evidence was lost: parse → chunk → retrieve → rerank → context → answer.
4. **Story Mode.** Guided enterprise scenarios that switch one stage at a time from the wrong choice to the right one, with live or replayed results.

Settings covers provider and key status, quota meters, a privacy (local-only) mode, and the governance and audit views.

**Stage map (follows your sequence)**
- **Ingestion:** 1 Load & Parse → 2 Chunk (+ enrich) → 3 Embed → 4 Index / Vector DB
- **Query:** 5 Query Transform (HyDE and similar) → 6 Retrieve → 7 Rerank → 8 Build Context → 9 Generate (choice of LLM) → 10 Cite → 11 Guardrails & Governance
- **Cross-cutting:** 12 Evaluate & Compare, including whole RAG architectures: agentic loops (Phase 10) and GraphRAG (Phase 11)

## 3. Architecture

```
┌──────────────────── Angular 22 SPA (host · ng serve :4200) ────────────────────┐
│ Inspector │ Stage Labs 1–12 │ Experiments │ Story Mode │ Settings/Governance    │
│ schema-driven forms · pdf.js + bbox overlays · ECharts · Mermaid · SSE client   │
└──────────────▲───────────────────────── REST (JSON) + SSE ─────────────────────┘
┌──────────────┴──────────── FastAPI backend (Docker · Python 3.12 · :8000) ─────┐
│ API routers → Run Manager (async jobs · event bus · persisted events)          │
│  ├ LangGraph pipelines: ingestion graph · query graphs (naive…agentic)         │
│  ├ Component Registry: parsers · transforms · chunkers · enrichers · embedders │
│  │   stores · query-transforms · retrievers · rerankers · context · citations  │
│  │   guards · evaluators                                                       │
│  ├ Provider layer: LLM/embedding/rerank clients · rate limits · caches · usage │
│  ├ Local Model Manager (HF/ONNX models · LRU · bounded CPU pool)               │
│  └ Storage: SQLite (metadata, runs, traces, audit) · artifact store (JSON/NPY) │
└─────┬──────────────────────────┬───────────────────────────┬───────────────────┘
┌─────▼───────┐       ┌──────────▼──────────┐     ┌──────────▼──────────────────────┐
│ Chroma 1.5  │       │ Ollama (host native)│     │ Free cloud APIs (optional keys) │
│ (container) │       │ :11434 gemma4, embed│     │ Groq · Gemini · OpenRouter ·    │
└─────────────┘       └─────────────────────┘     │ GitHub Models · HF · Voyage ·   │
                                                  │ Jina · Cohere                   │
                                                  └─────────────────────────────────┘
```

### 3.1 Stack
| Layer | Choice | Why |
|---|---|---|
| API | FastAPI, Pydantic v2, sse-starlette, structlog; uv with a lockfile and a CPU-only torch index | Async + streaming, typed contracts, small images |
| Orchestration | **LangGraph 1.2** for graphs; **LangChain 1.5** for model integrations (`langchain-groq`, `-google-genai`, `-ollama`, `-openai` for OpenAI-compatible endpoints such as OpenRouter, GitHub Models and the HF router) and for text splitters | Conditional loops (CRAG, Self-RAG, Adaptive, Agentic), native streaming with custom events, broad provider coverage |
| Technique code | Our own "white-box" components rather than opaque LangChain retrievers | Every intermediate value (generated queries, HyDE document, scores) can be shown in the UI |
| Vectors | **Chroma 1.5 server** as the primary store (we supply the embeddings, `embedding_function=None`); an exact NumPy baseline; `faiss-cpu` for the Index Lab; `bm25s` for sparse search. Later: Qdrant, pgvector, LanceDB adapters | Simple primary store; the other pieces let us teach ANN trade-offs |
| Parsing | pypdf, pdfplumber, Docling 2.x (layout model + TableFormer, RapidOCR), standalone RapidOCR, a vision-LLM page parser, MarkItDown for Office/HTML, pypdfium2 to render pages as images | Spans naive → heuristic → ML → OCR → VLM, all with permissive licenses |
| Local ML | sentence-transformers and FastEmbed (ONNX) for embeddings and cross-encoders; FlashRank; a shared HF cache volume | Runs on CPU, free, private |
| Safety | Presidio (+ spaCy); ProtectAI's prompt-injection DeBERTa classifier (Apache-2.0); Llama Guard via Groq, OpenRouter or Ollama; regexes for secrets | `llm-guard` is stale (last release May 2025, needs Python <3.13), so guards are built as explicit pipeline nodes instead |
| Evaluation | In-house metrics that follow RAGAS definitions, with the judge prompts visible; RAGAS as an optional cross-check | Transparent, cache-friendly, gentle on free-tier quotas |
| Frontend | Angular 22 (standalone, zoneless, signals), Material 3 + CDK, ngx-echarts / ECharts 6, pdfjs-dist 6 with a custom overlay layer, Mermaid, ngx-markdown, jsdiff, `openapi-typescript`, Vitest, Playwright | Versions checked compatible with Angular 22 |
| Observability | Our own trace store, which drives the UI; LangSmith or Langfuse optional through env vars | No hard dependency |

### 3.2 Key design decisions
1. **Self-describing component registry.** Each algorithm is one class with two parts:
   - `meta`: id, stage, summary, pros, cons, best-for, latency/cost class, license, whether data leaves the machine (local or cloud), and requirements.
   - A Pydantic `Params` model, which yields a JSON Schema.

   `GET /api/registry` returns the meta, the schema, and live availability (missing key, model not downloaded, blocked by privacy mode). The UI builds the config forms and Learn cards from this, so adding an algorithm takes one backend class plus one `content/components/<id>.md` file.
2. **One document format for every parser, with provenance.** Every parser outputs the same structure, `ParsedDocument`:
   - **Pages.**
   - **Elements.** Each has a type (title, section header, paragraph, list item, table, figure, caption, footnote, header/footer, formula), text and markdown, page and bounding box, section path, table cells (row/column, spans, header flag), figure references, its source (text layer, OCR or VLM), and its character span.
   - **`canonical_text`**: exactly the text that later stages see.

   A chunk's character span maps to elements, and elements map to page bounding boxes. That chain lets the UI highlight chunks, retrieval hits and citations on the PDF. Parsers without bounding boxes fall back to pdf.js text search.
3. **Cached stage outputs keyed by content.** Each output's key is a hash of the upstream key, component id, params and version. Changing one setting recomputes only the stages after it, so comparisons are cheap, and a lineage graph shows which parse, chunk and embed runs built an index. Each chunk keeps two texts: `text`, which goes to the LLM, and `embed_text`, which is what gets vectorized (it may include a context header or hypothetical questions).
4. **Runs with a typed event stream.**
   - `POST /api/runs` takes a kind (parse, chunk, embed, index, ingest, query, eval or experiment) and returns a `run_id`.
   - `GET /api/runs/{id}/events` streams SSE events: `stage.started`, `stage.progress`, `stage.artifact`, `stage.metric`, `llm.token`, `guard.decision`, `provider.rate_limited`, `run.completed`, `run.failed`.
   - Events are stored, so they can be replayed and a client can reconnect with `Last-Event-ID`. Runs keep going if the browser disconnects, and they can be cancelled.
   - LangGraph nodes emit events through `get_stream_writer()`, and a bridge translates LangGraph's `updates`, `custom` and `messages` streams into this format.
5. **Provider layer designed around free-tier limits.**
   - `llm/registry.yaml` lists each provider and model: capabilities (context window, vision, JSON and tool support), limits (requests/min, requests/day, tokens/min), a data-policy label, and the list price, used to show "what this would cost on a paid plan".
   - An async rate limiter keeps daily counters on disk and backs off and retries on HTTP 429. Fallback chains, a response cache (temperature 0) and an embedding cache (model + input type + text hash) all reduce calls.
   - The UI shows quota meters, and experiments show an estimated call budget before they run.
   - Ollama models are discovered automatically from `/api/tags`.
6. **Evaluation that works the same whichever parser or chunker is chosen.** A gold item holds a question, a reference answer, evidence quotes, key facts, a page, a type (factoid, table, multi-hop, unanswerable or global) and an optional note on the trap it sets.
   - A chunk counts as relevant if it approximately contains an evidence quote (normalised text, fuzzy partial match of 90 or more). So a parser that scrambles a table *correctly* fails retrieval.
   - Key facts are not used for relevance, because short facts can all appear in scrambled text. They check the answer instead (key-fact recall).
   - The same matcher checks whether the evidence survives each stage (parsed text, one chunk, top k, prompt, cited sources), which feeds the failure-attribution funnel.
7. **Local model manager.** Models load lazily and are evicted least-recently-used under a memory budget. A bounded CPU thread pool (an `anyio` capacity limiter) keeps Docling and embedding work off the event loop. A prefetch script warms the HF cache.
8. **Security of the app itself.** Uploads pass an allow-list with magic-byte checks, size and page caps, and parser timeouts. API keys live only on the server in `.env`. The API binds to localhost and CORS allows only the frontend origin. LLM and markdown output is always sanitized (never `bypassSecurityTrust*`), which is itself a governance lesson (OWASP LLM05).

### 3.3 Core contracts (sketch)
- **`PipelineConfig`** has an ingestion half (`parser, transforms[], chunker, enrichers[], embedder, store, sparse`) and a query half (`rag_type, transforms[], retriever, fusion, reranker, context, generator{provider, model, prompt, temperature}, citation, guards{ingest[], input[], retrieval[], output[]}`). Every slot is `{id, params}`. Saved configs are recipes in `recipes/*.yaml`, for example naive, advanced, hybrid-rerank, enterprise-finance and privacy-local.
- **Stage interfaces:** `Parser.parse`, `Transform.apply`, `Chunker.chunk`, `Enricher.enrich`, `Embedder.embed(texts, input_type)`, `VectorStore.upsert/search`, `QueryTransformer.transform`, `Retriever.retrieve`, `Reranker.rerank`, `ContextBuilder.build`, `CitationStrategy.prompt/postprocess`, `Guard.check` (returns pass, warn or block with reasons and redactions), and `Evaluator.score` (returns a value, an explanation and the judge prompt).
- **Endpoints:** `/api/registry`, `/api/providers` (+ `/test`), `/api/workspaces`, `/api/documents` (upload, file, page images), `/api/runs` (+ `/events`, `/cancel`), `/api/artifacts/{key}` (paginated), `/api/embeddings/{key}/projection`, `/api/goldsets`, `/api/experiments`, `/api/audit`, `/api/content`.

### 3.4 Development setup
- Single user, local only (confirmed): no login or multi-tenancy, keys in `.env`. Everything runs from Docker Compose, so hosting it later stays possible.
- `docker compose up` starts two containers:
  - `api`: FastAPI with the source bind-mounted and `uvicorn --reload`, plus volumes for `data/` and `hf-cache`.
  - `chroma`: pinned to the same version as the Python client.

  Optional profiles come later: `langfuse`, `qdrant`, `pgvector`.
- On the host, the container reaches Ollama at `http://host.docker.internal:11434`. Angular runs with `ng serve`, proxying `/api` to port 8000.
- Give the Docker Desktop VM at least 8 GB of RAM. The default local LLM is `gemma4:e4b`; save the 12b model for "private but slow" demos.
- Python code completion and debugging go through VS Code Dev Containers (attached to `api`), since the dependencies can't install natively.

### 3.5 Repository layout
```
RAG Case Study/
├─ docker-compose.yml · .env.example · README.md · docs/{architecture.md, adr/}
├─ backend/ pyproject.toml · uv.lock · Dockerfile
│  ├─ app/{main.py, settings.py}
│  ├─ app/api/          routers
│  ├─ app/core/         IR, chunk, config, event, trace models
│  ├─ app/registry/     Component base + registry
│  ├─ app/components/   parsers/ transforms/ chunkers/ enrichers/ embedders/ stores/ sparse/
│  │                    query/ retrievers/ rerankers/ context/ citations/ guards/ evaluators/
│  │                    graph/ (entity extraction, resolution, communities, local/global search)
│  ├─ app/llm/          registry.yaml, factory, rate_limit, cache, usage
│  ├─ app/models/       local model manager
│  ├─ app/pipelines/    ingestion graph, query graphs, event bridge
│  ├─ app/runs/ · app/storage/ · app/eval/ · app/governance/
│  ├─ scripts/          prefetch_models, generate_samples, smoke_providers
│  └─ tests/            unit/ integration/ fixtures/
├─ frontend/src/app/
│  ├─ core/      generated API types + client, sse.service, signal stores
│  ├─ shared/    schema-form, pdf-viewer+overlays, chunk-highlighter, charts, diff-view,
│  │             token-budget-bar, citation-chip, metric-card, learn-panel
│  └─ features/  inspector/ stages/<12 labs>/ experiments/ stories/ settings/
├─ content/  stages/*.md · components/*.md · scenarios/*.yaml · glossary.md
├─ samples/  documents/ (generated) · goldsets/*.json
└─ recipes/  *.yaml
```

## 4. Algorithm catalogue (✦ local/free · ☁ free-tier API)
| Stage | Options to implement | Signature visualization | Stage metric |
|---|---|---|---|
| 1 Load & Parse | pypdf (plain text) · pdfplumber (layout + heuristic tables) · Docling (ML layout + TableFormer, OCR on/off) · RapidOCR (scans) · vision-LLM page parse (Gemini ☁ / gemma4 ✦) · MarkItDown/Docling for DOCX/PPTX/HTML. Transforms: table format (flattened, markdown, HTML, row-sentences, LLM summary), header/footer removal, figure handling (skip, OCR, VLM caption) | PDF page with element boxes ↔ parsed view; A/B diff of two parsers; table grid | fact-survival %, tables recovered, seconds/page |
| 2 Chunk | fixed chars/tokens (+ overlap) · recursive · sentence groups · structure-aware (Markdown headers, Docling hierarchical/hybrid) · semantic (percentile/σ/IQR/gradient) · LLM propositions · parent–child · sentence-window. Enrichers: section breadcrumb ✦, LLM contextual summary ☁, hypothetical questions | chunk colors over text and page; size histogram vs the embedder's token limit; semantic distance curve | evidence-containment %, tables split, chunks truncated |
| 3 Embed | MiniLM-L6, bge-small/base, multilingual-e5-small, nomic v1.5 (Matryoshka), bge-m3 (optional) ✦ · Ollama embeddings ✦ · Gemini, Voyage, Jina, Cohere ☁ · BM25/SPLADE sparse · query/document prefix toggle · dimension truncation | 2-D map (PCA/UMAP) with a query probe; similarity heatmap; score distributions; model cards with a storage calculator | Hit@k / MRR / nDCG, ms per chunk |
| 4 Index / Vector DB | Chroma HNSW (space, M, ef_construction, ef_search) · exact baseline · BM25 index · metadata filters · Index Lab: FAISS Flat/HNSW/IVF/IVF-PQ/binary on a public BEIR subset · comparison matrix of vector DBs | recall vs latency vs memory curves; pre- vs post-filter | ANN recall vs exact search, p95 latency, bytes per vector |
| 5 Query Transform | none · rewrite · conversational condense · multi-query · **HyDE** · step-back · decomposition · self-query filters · router · index-side hypothetical questions (doc2query) | query vs HyDE vector on the map; generated variants | Δ Hit@k vs the raw query |
| 6 Retrieve | dense top-k / threshold · MMR · BM25 · hybrid (RRF; weighted α with min-max or z-score normalization) · metadata/ACL filter · parent-document · sentence-window · multi-vector | ranked hits with PDF highlights; overlap between strategies | Recall@k, MRR, context precision |
| 7 Rerank | none · cross-encoders (ms-marco-MiniLM, bge-reranker, mxbai-xsmall) ✦ · FlashRank ✦ · Jina/Voyage/Cohere ☁ · LLM listwise | slope chart of rank movement | nDCG gain vs added latency |
| 8 Build Context | token-budget packing per LLM · ordering (score, document order, lost-in-the-middle) · near-duplicate removal · compression (embedding filter, LLM extraction) · source-tagged formatting | token budget bar; final-prompt viewer | tokens used, evidence kept |
| 9 Generate | Ollama gemma4 ✦ · Groq, Gemini, OpenRouter `:free`, GitHub Models, HF ☁ · prompt templates (strict, lenient, must-abstain) | N-way streaming side-by-side; time to first token, tokens/s | faithfulness, relevancy, abstention |
| 10 Cite | inline markers + validation · structured JSON with verbatim quotes + quote-span check · post-hoc attribution | click a citation → the highlighted span on the PDF | citation precision/recall, quote match % |
| 11 Guard & Govern | ingest: PII, secrets, hidden-text/injection scan, sensitivity → ACL labels · input: injection classifier, Llama Guard, topic scope · retrieval: ACL persona · output: groundedness gate, PII leakage, numeric grounding, citation required · audit log, data-egress map, privacy mode | guard timeline; Attack Lab; egress map | block/flag rates, leak tests passed |
| 12 Evaluate | golden sets (bundled, synthetic, manual) · metric suite · grids/ablations · RAG-type presets | leaderboard; quality-vs-latency scatter; Sankey funnel of evidence loss | composite score + per stage |
| Architectures | Naive · Advanced · Corrective RAG · Self-RAG · Adaptive RAG · Agentic RAG · **GraphRAG** (entity graph + community summaries; local and global search) | live LangGraph graph with the executed path; interactive knowledge graph | head-to-head win rate per question type |

## 5. Implementation phases
Each phase ends with a demo you can run, and includes drafting the Learn content for its stages. Live measured numbers are preferred over quoted benchmarks.

**Phase 0 — Foundations**
- **Repo:** `git init`, the monorepo skeleton, `.env.example`, and four ADRs: stack; backend in a container (Intel macOS wheels); component registry; content-keyed cache plus runs/SSE.
- **Backend:**
  - App factory, settings, logging.
  - SQLite + Alembic tables: workspaces, documents, artifacts, runs, run_events, audit.
  - Artifact store and the registry base with `/api/registry`.
  - Run manager with SSE and a demo run.
  - Provider registry YAML with `/api/providers` health and test (Ollama discovery, key detection, 1-token ping).
  - Skeletons for the rate limiter and caches; `scripts/smoke_providers.py`.
- **Docker:** `python:3.12-slim` + uv + the CPU torch index + system libraries for OpenCV and OCR; compose with `api` and `chroma`.
- **Frontend:**
  - Angular 22 app shell: a header with a 12-stage pipeline strip, side navigation, routes for every mode.
  - Supporting pieces: SSE service, OpenAPI type generation, schema-form, Providers page, Markdown content renderer.
- **Demo:** `docker compose up` and `npm start`. The Providers page lists both gemma4 models and shows which of Groq, Gemini and OpenRouter are configured. The demo run streams events live.

**Phase 1 — Walking skeleton: naive RAG end to end**
- **Baseline per stage:** pypdf → recursive chunker → bge-small (local) → Chroma → dense top-k → simple context packer → Groq, Gemini or Ollama → inline `[n]` citations.
- **Graphs:** LangGraph ingestion graph and naive query graph, the event bridge, and output caching.
- **Sample corpus:** `scripts/generate_samples.py` produces three synthetic, copyright-free "trap" PDFs. Each has a golden set with factoid, table, multi-hop, unanswerable and global questions.
  - **Finance annual report:** two-column layout, segment tables with merged cells, a revenue chart, footnotes, repeated headers and footers.
  - **HR policies & records:** employee PII, a salary-band table, confidentiality labels for the access-control demos, a hidden white-text prompt injection.
  - **Technical manual:** labelled diagrams, part-number (SKU) tables, numbered procedures, safety warnings, one scanned page.
- **Evaluation and UI:** the evidence matcher, Hit@k and MRR. Inspector v1 covers upload → live ingest progress → ask → one panel per stage with its output and timing.
- **Demo:** ask a table question about the sample report and inspect every stage. The naive pipeline gets it wrong, which sets up Phase 2.
- **As built:**
  - Embeddings use FastEmbed (ONNX), so PyTorch is not needed yet.
  - The finance table stores its cells in layered (shuffled) order. A column-by-column order was not enough, because a reasoning model re-aligned the columns by counting positions.
  - The answer was wrong (15.2% with reasoning off, 6.1% with gemma4's default silent reasoning) instead of 18.4%, with Hit@5 = 0 and the evidence lost at Load & Parse.
  - Thinking models' reasoning tokens count against `max_tokens`, so the generator has a `reasoning` setting (default off) and reports answers cut off by the token limit.

**Phase 2 — Lab 1: Load & Parse**
- **Build:**
  - Parsers: pdfplumber, Docling (OCR toggle), RapidOCR, the vision-LLM page parser (capped page count), Office/HTML via MarkItDown or Docling.
  - Transforms: table format, header/footer removal, figure handling.
  - Metrics: seconds/page, element counts, tables recovered, **fact-survival**, hidden-text flags.
  - UI: element boxes over the page, parsed views (Raw / Markdown / Elements / Tables), A/B diff, license and egress badges.
- **Demo:** pypdf flattens the table and few facts survive; Docling keeps the structure. The VLM describes the chart, and OCR recovers the scanned page.
- **As built** (see [ADR 0005](adr/0005-parsers-transforms-and-parse-lab.md)):
  - Every parser builds typed elements with `DocumentBuilder`; tables keep their grid, and OCR lines keep a confidence. Transforms are an ordered list of slots after the parser, each step cached by a chained content key, shared by ingest and the lab's `parse` run.
  - Fact survival on the samples (distinct gold quotes found in the parsed text):

    | Parser | Finance | HR | Manual | Seconds per page |
    |---|---|---|---|---|
    | pypdf | 5/8 | 7/7 | 5/7 | ~0.01–0.07 |
    | pdfplumber | 7/8 | 7/7 | 5/7 | ~0.1 |
    | RapidOCR (scanned pages only) | 7/8 | 7/7 | **7/7** | ~0.1, ~1 on the OCR'd page |
    | Docling (OCR on) | 7/8 | 7/7 | **7/7** | 2–7 |
    | Vision LLM (page 4, gemma4) | **8/8** | – | – | ~100 for the page (cached after) |

    pdfplumber and Docling recover the scrambled table; only the vision model reads the chart's "Q3 331.2"; every parser, Docling included, passes the HR page's white-text injection on, which the hidden-text scan flags.
  - MarkItDown 0.1.9 uses pdfplumber for PDFs. Its DOCX math pre-processing can strip XML namespaces, so the parser keeps the original file when that happens.
  - The VLM parser and the vision-caption figure transform go through `LLMGateway.resolve_vision`: Gemini, then OpenRouter, then Ollama (gemma4 accepts images).

**Phase 3 — Lab 2: Chunking and enrichment**
- **Build:**
  - All the chunkers from the catalogue. The semantic chunker is our own code so the distance curve can be shown.
  - Enrichers: breadcrumb, LLM contextual summary, hypothetical questions.
  - Diagnostics: tokens per embedder tokenizer, silent-truncation warnings, split tables, orphan headings, **evidence-containment**.
  - UI: chunk overlays, histogram against the token-limit line, distance curve with threshold, `text` vs `embed_text` inspector, A/B compare.
- **Demo:** fixed-size chunking cuts the table mid-row and gets flagged; structure-aware chunking keeps it whole, and containment rises.
- **As built** (see [ADR 0006](adr/0006-chunkers-enrichers-and-chunk-diagnostics.md)):
  - Chunkers: fixed (characters or tokens), recursive, sentence groups, structure-aware (hierarchical / hybrid over typed elements, Docling-style), semantic (own code with the distance-curve trace), sentence window, parent–child, LLM propositions. Enrichers: breadcrumb, contextual summary, hypothetical questions, as an ordered, cached list after the chunker (`IngestConfig.enrichers`).
  - A chunk's span is what is embedded; `text` may be a wider window (`meta["window"]`). Enrichers change `embed_text` only, unless asked otherwise.
  - Finance sample with pdfplumber: fixed 200-character windows contain 5/8 gold quotes and cut the table mid-row; structure-aware hybrid contains 7/8, keeps table, caption and footnote together, and is the only chunker with no cut tables or orphan headings across the three samples. The same chunks measured with MiniLM's 256-token limit lose 319 characters of the table.
  - `recipes/structured.yaml` is the first alternative recipe: pdfplumber, structure-aware hybrid, breadcrumb.

**Phase 3.5 — Compare layout and word-level page geometry** (added after Phase 3; see [ADR 0007](adr/0007-word-geometry-and-compare-layout.md))
- **Build:** collapsible Compare settings with one-line summaries; results aligned row by row (CSS subgrid) with shared view, page and selection; a per-file word index and an order-independent alignment that places any parser's text on the page at word level, with confidence, unplaced text and missed words.
- **Demo:** pypdf gets a page overlay whose reading path zig-zags across the finance table; a fixed-size chunk cut is visible inside a table row; a fused two-column line maps to boxes in both columns.

**Phase 4 — Labs 3–4: Embedding and vector store**
- **Build:**
  - All embedders and the embedding cache, the prefix toggle, Matryoshka truncation, sparse indexes.
  - Chroma HNSW parameters, the exact baseline, metadata filters.
  - Index Lab: FAISS on a public BEIR subset downloaded on demand.
  - Retrieval metrics per embedder, top-k agreement between models, score distributions (showing why fixed thresholds don't transfer between models).
  - UI: projection map with a query probe, heatmap, model cards with a "storage/cost at 10M chunks" calculator, Index Lab curves, artifact lineage graph.
- **Demo:** switching MiniLM → bge-small → Gemini changes Hit@5. A multilingual query works only with the multilingual models.

**Phase 5 — Labs 5–6: Query transformation and retrieval**
- **Build:**
  - All query transforms, including HyDE and multi-query, and a doc2query multi-vector index.
  - All retrievers, including hybrid search with RRF or weighted fusion.
  - UI: ranked hits with PDF highlights, overlap across strategies, a HyDE view (query vs hypothetical answer vs the gold chunk on the map), results per query variant, metric deltas.
- **Demo:** on a part-number (SKU) question, dense search fails and BM25 or hybrid succeeds. On a vague question, HyDE raises Hit@k.

**Phase 6 — Labs 7–8: Reranking and context building**
- **Build:**
  - Rerankers: local cross-encoders, FlashRank, the API rerankers, LLM listwise.
  - Context builders: budget packing sized to the chosen LLM, ordering strategies, deduplication, compression, source tags.
  - UI: rank-movement slope chart with the added latency, token budget bar, final prompt colored by chunk, a "dropped and why" list.
- **Demo:** the reranker lifts the gold chunk from #7 to #1. A tight token budget drops the evidence and the answer goes wrong.

**Phase 7 — Labs 9–10: Generation (choice of LLM) and citations**
- **Build:**
  - Providers: Groq, Gemini, OpenRouter, Ollama, plus optional GitHub Models, HF and generic OpenAI-compatible. Streaming, fallbacks and quota meters.
  - Prompt templates.
  - Three citation strategies, each with verification. A citation chip highlights the exact span on the PDF.
  - Generation metrics v1: faithfulness, relevancy, citation precision/recall, abstention. The judge model is selectable and its reasoning is visible.
  - UI: N-way comparison on identical context.
- **Demo:** three or more free LLMs answer from the same context; one hallucinates on an unanswerable question. Clicking a citation jumps to the highlighted source.

**Phase 8 — Lab 11: Security and governance**
- **Build — guards:**
  - Ingest: PII detection and redaction, secrets, hidden-text and injection scans, sensitivity labels that become ACL metadata.
  - Input: heuristics plus the DeBERTa classifier, Llama Guard, topic scope, PII in the query.
  - Retrieval: an ACL persona switcher (Intern / Analyst / HR Admin) enforced as a metadata filter, which can be switched off to show leakage.
  - Output: groundedness gate, PII leakage, numeric grounding, citation required.
- **Build — governance:** audit log, data-egress map, privacy mode, a consent prompt before document text goes to a cloud provider, data-policy labels, and an OWASP LLM Top-10 mapping. The Attack Lab has preset attacks.
- **Demo:** the hidden-text injection PDF gets caught. The intern persona cannot retrieve salary chunks. PII is masked before cloud embedding.

**Phase 9 — Evaluation and experiments**
- **Build:**
  - A synthetic golden-set generator for uploaded documents (factoid, table, multi-hop, unanswerable), with a review/edit UI and manual entry.
  - A consolidated metric suite covering ingestion, retrieval, generation and operations (latency per stage, tokens, what it would cost on a paid plan, quota).
  - An experiment runner for grids and one-factor-at-a-time ablations. It estimates the budget against free-tier limits, runs in the background with progress, and keeps its results.
  - UI: leaderboard, quality-vs-latency scatter, per-stage ablation bars, radar chart per recipe, Sankey failure funnel, drill-down into each question's trace.
  - An optional RAGAS cross-check.
- **Demo:** a 12-configuration ablation runs within free-tier quotas. The funnel shows that parse and chunk losses dominate on table questions.

**Phase 10 — RAG architectures and full-pipeline comparison**
- **Pipeline builder** that saves and loads recipes.
- **Presets as LangGraph graphs:**
  - Naive
  - Advanced: rewrite + hybrid + rerank
  - Corrective RAG: grade the retrieved documents, then rewrite and re-retrieve or fall back to web search
  - Self-RAG: a reflection loop on groundedness and usefulness
  - Adaptive RAG: a router based on question complexity
  - Agentic RAG: a tool-calling agent
- **Run views:** a live graph view (executed path highlighted, loop counters), a trace waterfall, A/B/N recipe comparison.
- **Sharing:** report export (Markdown/PDF) and record/replay snapshots, so demos can run offline with no API calls.
- GraphRAG plugs into the same builder and comparison views in Phase 11.
- **Demo:** the same question through Naive and Corrective RAG shows the corrective loop. Replay works offline.

**Phase 11 — GraphRAG**
- **Graph build (an alternative index):**
  - The LLM extracts entities and relations from each chunk using structured output: name, type, description; source, target, relation, strength. Each item keeps its source chunk ids for provenance.
  - Entity resolution normalizes names and merges near-duplicates by embedding similarity.
  - Community detection (Leiden, falling back to NetworkX Louvain), then one LLM summary per community.
  - The graph is stored as a NetworkX graph in the artifact store, so no graph database is needed locally.
- **Search:**
  - Local search: match the question to entity descriptions, expand to neighbouring entities, then collect their relations, source chunks and community summaries.
  - Global search: map-reduce over the community summaries, for "what are the main themes" questions.
- **Cost control:** a call-budget estimate and a page cap before building. Extraction can run on Ollama (slow, but free and private). Prebuilt graphs ship for the three sample documents, so demos spend no quota.
- **UI:**
  - An interactive knowledge graph (ECharts force layout, coloured by community and entity type) that highlights the traversal for each question.
  - A panel of community summaries.
  - GraphRAG and vector RAG answers side by side.
- **Evaluation:** for global questions, pairwise LLM judging on comprehensiveness, diversity and empowerment (the criteria from the GraphRAG paper); the standard metrics for factoid questions.
- **Demo:** GraphRAG should win on a global question such as "What are the main risk themes across the business segments?". On a single-fact table question, vector RAG should match it at a fraction of the cost.

**Phase 12 — Story Mode, content and hardening**
- **Story Mode scenarios**, defined in YAML (a document, a question, step-by-step configuration switches, narration):
  - **Finance:** parser and chunker choices decide whether the table figures survive, then the numeric-grounding guard, citations pointing to the exact table cell, and GraphRAG for cross-segment themes.
  - **HR:** PII redaction before cloud embedding, intern vs HR-admin access personas, the hidden injection, and privacy mode on local Ollama (a data-residency lesson).
  - **Technical manual:** VLM/OCR for the diagrams and the scanned page, SKU lookups that need BM25 or hybrid search, reranking for procedures, and a technician asking in another language.
- **Content:** per-stage enterprise decision guides, a glossary, and a home-page "RAG map".
- **Hardening:** model prefetch and warmup, accessibility, error states, documentation, CI (lint, unit, e2e).
- **Out of scope for now (could be added later):** multimodal page-image retrieval, RAPTOR, a legal-contract sample, multi-user login and hosting.

## 6. Verification
- **Backend:** `docker compose exec api uv run pytest`, covering:
  - unit tests per component: fixture PDFs, chunk invariants, and RRF/MMR/metric math against known values
  - a registry contract test (every component's schema and meta must be valid)
  - LangGraph and GraphRAG tests using LangChain's fake chat models, with a fixed seed for community detection
  - API and SSE tests with httpx

  `-m integration` runs the tests that need Ollama or provider keys. Ruff and mypy also run.
- **Frontend:** Vitest for stores, SSE parsing and the schema-form; Playwright end-to-end tests for each phase's demo flow.
- **Regression:** the baseline recipe's metrics on the bundled golden sets are saved as a snapshot, using cached LLM responses so results are repeatable. A significant drop fails the build.
- **Acceptance:** each phase's **Demo** item, run in the browser against the sample corpus.

## 7. Risks and mitigations
| Risk | Mitigation |
|---|---|
| Free-tier quotas and rate limits, especially for compare views and experiments | Caches, a rate limiter with daily counters, budget estimate plus confirmation, local fallbacks, replay snapshots |
| CPU-only speed (Docling, local LLM, UMAP) | Page caps, progress events, output caching, prefetch, PCA as the default projection, a cloud LLM as the default |
| 16 GB RAM shared by the Docker VM and Ollama | 8 GB for the VM, LRU model eviction, gemma4:e4b as the default |
| Providers and models change over time | Model IDs live in the config registry, never in code; the Phase 0 smoke test checks them |
| Licenses: PyMuPDF (AGPL), marker (GPL), Llama/Gemma model licenses | Kept out of the core, or optional with license badges; this doubles as an enterprise lesson |
| Free tiers may train on submitted data | Egress labels, a consent prompt, privacy mode, synthetic sample documents |
| GraphRAG ingestion is LLM-heavy | Budget estimate before building, a page cap, the Ollama option, prebuilt graphs for the sample documents |
| Scope creep | Phase gates with a demo at each one; out-of-scope items listed explicitly |

## 8. Decisions confirmed
- **Audience:** local, single user. No auth or multi-tenancy; keys in `.env`; Ollama is relied on for private mode.
- **RAG architectures:** Naive and Advanced, plus agentic loops (Corrective RAG, Self-RAG, Adaptive RAG, Agentic RAG) in Phase 10 and GraphRAG in Phase 11. Multimodal page retrieval and RAPTOR are out of scope for now.
- **Demo domains:** finance annual report, HR policies & records, technical manual.

## Sources
- https://openrouter.ai/blog/tutorials/free-llm-apis-compared/
- https://continuumcode.ai/guides/free-llm-api/
- https://plugsky.com/free-llm-api
- https://perkstack.co/blog/voyage-ai-free-tier
- https://aicredits.dev/submissions/156-jina-ai-10m-free-tokens-shared-across-embeddings-reranker-reader-classifier
- https://www.activepieces.com/blog/jina-ai-api-pricing-token-costs-limits-2026
