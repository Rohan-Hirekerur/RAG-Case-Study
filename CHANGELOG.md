# Changelog

One entry per phase, newest first. The checklist of what's done and what's next is in the [README](README.md#progress); the full design is in [docs/architecture.md](docs/architecture.md).

## Phase 2: Load & Parse lab — 2026-11-29

### Added

- **Parsers** (each with a Learn card in `content/components/`):
  - `parser.pdfplumber`: reading order from character positions, two-column detection, ruled tables kept as grids, headings, running headers and footers, image placeholders.
  - `parser.rapidocr`: PaddleOCR models on ONNX Runtime. Pages without a text layer are OCR'd (or every page, as an option), with a confidence per line.
  - `parser.docling`: ML layout model, TableFormer (fast or accurate), optional RapidOCR, and native DOCX, PPTX, XLSX and HTML.
  - `parser.vlm`: renders the most visual pages (or chosen ones) and asks a vision model for Markdown, with a strict page cap. Uses Gemini, OpenRouter or gemma4 on Ollama, through the gateway's rate limits and response cache.
  - `parser.markitdown`: Office and HTML to Markdown, one page per slide.
- **Transforms**, an ordered list after the parser, each step cached separately:
  - `transform.table_format`: Markdown, HTML, flattened or one sentence per row;
  - `transform.header_footer`: by the parser's labels, or lines repeated at page edges;
  - `transform.figures`: keep, drop, OCR or vision-LLM caption.
- **Shared building blocks:** `DocumentBuilder`, `TableData` and renderers, and Markdown-to-elements splitting. `Element` gains `table`, `level` and `confidence`. `Parser.formats` and `Parser.aparse(…, ParseContext)` are new, and `LLMGateway.resolve_vision` accepts image content blocks.
- **Uploads** accept DOCX, PPTX, XLSX and HTML. The type is checked by content, macros and zip bombs are refused, and non-PDF files download as sandboxed attachments.
- **Parse Lab backend:**
  - The `parse` run kind and a typed `ParseLabResult`, also at `GET /api/runs/{id}/parse-result`.
  - `GET /api/parsed/{key}`, cached page images at `GET /api/documents/{id}/pages/{n}/image`, and `GET /api/documents/{id}/hidden-text`.
  - Metrics: seconds per page, element and source counts, tables with a grid, **fact survival** against the golden set, and **hidden-text flags** (white, tiny or off-page text), each saying whether the parser passed it on.
- **Load & Parse Playground:** document picker (samples or any supported upload), parser picker with egress, license, speed and format badges and pros and cons, schema-driven settings, transform toggles. Results show the page with clickable element boxes and the Raw, Markdown, Elements and Tables views.
- **Compare tab:** two configurations on one document, with a metric table, a per-fact kept/lost table, a line diff (raw or Markdown) and both results side by side.
- **Learn content:** the Load & Parse stage page now describes the lab and the measured results. [ADR 0005](docs/adr/0005-parsers-transforms-and-parse-lab.md) records the design.
- **Tests:** 119 backend unit and API tests, 3 integration tests (now including Docling with real models), 35 frontend unit tests and 4 new Playwright tests (`e2e/phase2.spec.ts`).

### Notes

- **Demo results:**
  - Finance fact survival is 5/8 with pypdf and 7/8 with pdfplumber or Docling, which recover the scrambled table.
  - Only the vision model reads the chart's "Q3 331.2" (8/8). On local gemma4 that takes about 100 s, and repeat runs replay from cache.
  - RapidOCR and Docling recover the manual's scanned page (7/7, against 5/7).
  - Every parser, Docling included, passes the HR white-text injection on, and the lab flags it.
- **Image size:** CPU-only PyTorch (for Docling) adds about 2 GB. Docling's models (about 570 MB) live in the `hf-cache` volume; RapidOCR's are baked into the image.
- **MarkItDown 0.1.9 bug:** its DOCX math pre-processing can strip XML namespaces, so the parser keeps the original file in that case. Its PDF path now uses pdfplumber, not plain pdfminer.
- **Honest timings:** parse time is measured inside the worker thread, so a run queued behind another no longer reports inflated seconds per page.
- **Table format and matching:** "one sentence per row" lowers literal fact survival (7/8 to 5/8 on finance) although no facts are lost, because quotes no longer match word for word.

## Phase 1 fix: empty answers from thinking models — 2026-11-29

### Fixed

- **Empty answers from local models.** `gemma4:e4b` reasons silently before it answers, and those hidden tokens count against `max_tokens`. On longer prompts it spent the whole 700-token budget thinking and stopped before writing anything, so the run completed with no answer and no time to first token.
  - The generator has a new `reasoning` setting: `off` (the new default), `on` or `model_default`. With reasoning off, a question that came back empty now gets a complete answer, with the first token in about 23 s.
  - When reasoning is on, it is captured and streamed separately. The Generate panel shows it under "Model reasoning", and the Inspector's Ask card has a toggle for it.
  - Answers that stop at the token limit (`finish_reason: length`) now show a warning saying why and what to change.
  - The default `max_tokens` is now 1024, because step-by-step answers came close to 700.
- **Clicks landing in the wrong place on the Inspector.** The busy progress bar appeared above the page and shifted it under the pointer. It now has a fixed-height slot.

### Notes

- The finance demo still fails as intended: with reasoning off, gemma4 answers 15.2% (Industrial Automation's margin) instead of 18.4%.

## Phase 1: Walking skeleton, naive RAG end to end — 2026-11-29

### Added

- **Baseline components** (one per stage, each with a Learn card in `content/components/`):
  - `parser.pypdf`, `chunker.recursive` (800/100), `embedder.fastembed` (bge-small-en v1.5, local ONNX, cached), `vector_store.chroma` (cosine HNSW);
  - `retriever.dense` (top-5), `context_builder.simple` (numbered sources in a token budget), `generator.llm`, `citation.inline` (checks every `[n]`).
- **LLM gateway** (`app/llm/gateway.py`): resolves `auto` to the first configured free cloud tier, otherwise Ollama. It applies the rate limiter, records usage, replays cached temperature-0 answers and streams tokens.
- **Pipelines** (LangGraph):
  - The ingestion graph (parse → chunk → embed → index) caches every stage by a content key, so re-ingesting is instant and changing one setting recomputes only what follows.
  - The naive query graph emits an event for all 12 stages; the stages it doesn't use are marked as skipped, with the phase that adds them.
  - An event bridge forwards `get_stream_writer()` events to the run's SSE stream.
- **Documents API:**
  - Upload with a PDF allow-list, magic-byte, size and page checks, and de-duplication.
  - File download and delete, which also removes the document's vector collections.
  - Sample import, golden sets, recipes (`recipes/naive.yaml`) and a paged artifacts endpoint.
- **Sample corpus:** `scripts/generate_samples.py` writes three deterministic PDFs and golden sets with 26 questions (factoid, table, multi-hop, unanswerable, global):
  - **finance:** an out-of-order segment table with merged and blank cells, a chart, footnotes, two columns, running headers;
  - **HR:** PII, salary bands, per-page confidentiality labels, a hidden white-text prompt injection;
  - **manual:** a diagram legend, a SKU table, a numbered procedure, a scanned page.
- **Evaluation skeleton** (`app/eval/`): a normalised fuzzy evidence matcher, Hit@k, MRR, key-fact recall, and an evidence-survival funnel that names the stage where the evidence was first lost.
- **Pipeline Inspector v1:**
  - Choose a sample or upload a PDF, ingest it live, pick a golden question, choose a provider and model, and ask.
  - One panel per stage: parsed pages, a chunk histogram, vectors, the index, ranked hits with evidence flags, the token budget and final prompt, the streamed answer, clickable citations, and metrics with the funnel.
- **Learn content:** a "naive baseline" section on each of the 12 stage pages.
- **Tests:** 92 backend unit and API tests, 2 integration tests (real bge-small and Ollama), 29 frontend unit tests and 6 Playwright tests, including the Phase 1 demo.

### Notes

- **Demo result:** asked for Cloud Services' FY2025 operating margin, naive RAG with `gemma4:e4b` answers **6.1%** with a confident `[1]`; the correct figure is 18.4%. Hit@5 is 0, and the funnel shows the evidence row never existed in pypdf's text.
- **Building the demo:**
  - A column-by-column table was not enough: gemma4 re-aligned the columns by counting positions. Even blank cells didn't stop it.
  - The table now stores its cells in layered (shuffled) order, as design tools often do. Nothing in the text can recover it; the layout-aware parsers in Phase 2 can.
- **Retrieval relevance uses evidence quotes only.** Key facts are used to check answers, because short facts such as "Cloud Services" and "18.4%" can both appear in scrambled text. This is recorded in the architecture document.
- **Embeddings use FastEmbed (ONNX)** instead of sentence-transformers for now, so Phase 1 doesn't pull in PyTorch.
- **Local generation is slow:** `gemma4:e4b` reasons before answering, so the first token takes about 80 s on this CPU. Cached answers replay instantly.

## Process — 2026-11-29

- Added [CLAUDE.md](CLAUDE.md), the working guide every session follows:
  - start-of-session checks;
  - milestone commits, plus resume notes when a session ends mid-phase;
  - the end-of-phase checklist;
  - rules for saving context and API quota;
  - conventions and known gotchas.

## Phase 0: Foundations — 2026-11-29

### Added

- **Architecture and decisions:** [docs/architecture.md](docs/architecture.md) holds the approved architecture and 13-phase roadmap. Four ADRs cover the stack, running the backend in a container, the component registry, and cached artifacts with event-streaming runs.
- **Backend** (runs in Docker; Python 3.12):
  - FastAPI with SQLite and Alembic migrations.
  - A content-keyed artifact store for stage outputs.
  - A self-describing component registry, with a demo component.
  - Background runs that stream events to the browser, replay them after a reconnect, and can be cancelled.
- **Model providers:** a catalogue of 11 providers (Ollama, Groq, Gemini, OpenRouter, GitHub Models, Hugging Face, Voyage, Jina, Cohere, Mistral, Cerebras). It includes live model discovery, a one-click connectivity test, daily usage counters, a rate limiter, response and embedding caches, and `scripts/smoke_providers.py`.
- **Frontend** (Angular 22, Material 3):
  - App shell with a 12-stage pipeline strip and a status indicator.
  - Stage labs with a Learn tab, and placeholders for the Playground and Compare tabs.
  - Providers page and a Developer page with a live demo run.
  - A settings form generated from each component's schema.
  - TypeScript types generated from the API.
- **Case-study content:** an overview page and first-draft Learn pages for all 12 stages.
- **Tests:** 51 backend unit and API tests, 1 Ollama integration test, 25 frontend unit tests and 4 Playwright end-to-end tests.

### Notes

- The backend only runs in Docker: current torch, onnxruntime and pymupdf releases have no Intel-macOS wheels.
- Replaced `ngx-markdown` with `marked`, because its optional plugin imports broke `ng serve`.
- Fonts and icons are self-hosted, so the app works offline and makes no third-party requests.
