# CLAUDE.md — working guide for the RAG Playground

This project is built **one phase at a time across many sessions**. This file is the operating manual for every session: how to pick up where the last one stopped, how to work without using up context or free-tier quotas, and how to leave the repo so the next session can resume.

---

## 1. What this project is

An interactive case study of Retrieval-Augmented Generation. A user uploads a document and asks a question. They then see what the system "perceives" at each of 12 stages, swap the algorithm at any stage, and watch the evaluation metrics change. The written case study (algorithms, pros and cons, enterprise consequences) is shown alongside in each stage's **Learn** tab.

| What | Where |
|---|---|
| Full design and 13-phase roadmap (Phase 0–12) | [docs/architecture.md](docs/architecture.md) |
| Decisions and their reasons | [docs/adr/](docs/adr/) |
| **What's done and what's next (the checklist)** | [README.md → Progress](README.md#progress) |
| What changed in each phase | [CHANGELOG.md](CHANGELOG.md) |
| Case-study text shown in the app | [content/](content/) (`home.md`, `stages/*.md`, later `components/*.md`, `scenarios/*.yaml`) |

**Confirmed scope:**
- **Audience:** single user, running locally, no login.
- **RAG types:** Naive and Advanced, plus agentic loops (Corrective RAG, Self-RAG, Adaptive RAG, Agentic RAG) in Phase 10 and GraphRAG in Phase 11.
- **Demo domains:** a finance annual report, HR policies & records, and a technical manual.
- **Out of scope for now:** multimodal page retrieval, RAPTOR, a legal sample, hosting.

---

## 2. Session protocol

### 2.1 Start of a session (keep it cheap)

1. Read **only** these:
   - the `README.md` Progress section, to find the first unchecked phase or item and any **Resume notes**;
   - the newest `CHANGELOG.md` entry;
   - `git log --oneline -10` and `git status --short`.
2. Read the **one** section of `docs/architecture.md` for the current phase (`grep -n "Phase N" docs/architecture.md`, then read just those lines). Don't read the whole file.
3. Check the environment:
   ```bash
   docker info >/dev/null 2>&1 || open -a Docker          # wait until `docker info` succeeds
   docker compose up -d && curl -s localhost:8000/api/status
   ```
4. State in one or two lines which phase and item you're starting, then work.

### 2.2 During a session

- Work through the phase's checklist items in order. **Tick each item in the README as it's finished.**
- **Commit at every milestone** (a working, tested slice), not only at the end of the phase. A session can then end at any point without losing work. Use `Phase N (wip): <what>` for milestone commits.
- After each substantial change, run the **narrowest relevant tests** first and the full suite before committing (§6).

### 2.3 When context is getting full, or before stopping mid-phase

Write a handoff so the next session can resume without rereading code:

1. In the README, under the current phase, add or refresh a `**Resume notes:**` block:
   - what's half-done, with file paths;
   - the exact next step;
   - any failing test or open question.
2. Commit: `Phase N (wip): handoff — <next step>`.
3. Tell the user to continue in a new chat with: *"Continue Phase N from the README resume notes."*

### 2.4 End of a phase (the definition of done; always do every step)

1. Run the phase's **Demo** from `docs/architecture.md` end to end and confirm it works in the browser (Playwright).
2. Run the full checks (§6). They must all pass.
3. Update the **README Progress** section:
   - tick everything done;
   - remove the Resume notes;
   - list the **next phase's items** as unchecked boxes (copy them from `docs/architecture.md`).
4. Add a **CHANGELOG.md** entry for the phase, covering what was added and anything notable.
5. Update **docs/architecture.md** and/or add an **ADR** if the design changed.
6. Update the Learn content in `content/stages/<slug>.md` for the stages the phase touched.
7. Commit: `Phase N: <title>`, with a short bulleted body and the attribution trailer (§9).
8. Push only if the user asks. There is no remote yet.

### 2.5 Periodic health check (start of each phase, or every few sessions)

- `docker compose exec api python -m scripts.smoke_providers` checks that keys work and curated model IDs still exist. Free-tier model lists change often; fix `backend/app/llm/registry.yaml` when a curated model disappears.
- `docker compose exec api pytest -m integration` runs against the real Ollama.
- Check that the README checklist and CHANGELOG match `git log`.

---

## 3. Context and token economy (read this before exploring)

- **Never read these:** `frontend/node_modules`, `frontend/.angular`, `frontend/dist`, `backend/uv.lock`, `frontend/package-lock.json`, and the generated `frontend/src/app/core/api/schema.d.ts` (look up single types with `grep -n "TypeName: {" -A 20`).
- **Search before reading.** `grep -rn` or `find` first, then read the exact lines with `offset`/`limit`. Read whole files only when you are editing them.
- **Filter command output.** Pipe long output to `tail -n 30`. Hide compose noise with `grep -v -E "^ ?(Container|Network|Volume)"`. Use `pytest -q` and `npx ng test --watch=false 2>&1 | grep -E "Test Files|Tests |FAIL"`.
- **Don't re-verify what a tool already confirmed.** Edit and Write fail loudly, so don't re-read files after editing them.
- **One phase per session** where possible. Phases 4, 7, 8 and 10 are large; plan to finish them across two sessions, using milestone commits and resume notes.
- **Prefer existing helpers over new code.** Check §5 for the extension points before writing anything.
- **Free-tier quotas are a budget too.** Never call cloud LLMs in unit tests; use LangChain fake chat models. Use the response and embedding caches, and estimate call counts before running experiments.

---

## 4. Environment constraints (important)

- **The host is an Intel Mac (x86_64) with 16 GB RAM and no GPU.** Current `torch`, `onnxruntime` and `pymupdf` have no macOS x86_64 wheels, so **all backend Python runs in Docker**. Never run `pip`, `uv sync` or `pytest` for the backend on the host. `uv lock` on the host is fine: it only resolves, for Linux.
- **Ollama runs natively on the host** (`gemma4:e4b` is the default and `gemma4:12b-it-qat` is slow). Containers reach it at `http://host.docker.internal:11434`. It is CPU-only, so expect about 5–10 tokens/s. Cloud free tiers are the default for interactive speed.
- **The Docker VM has about 8 GB, shared with Ollama.** Load models lazily, evict ones not used recently, and keep defaults small.
- **The frontend runs natively** on Node 26 and Angular 22, proxying `/api` to `127.0.0.1:8000`.
- **API keys go in the repo-root `.env`** (git-ignored). After editing it, run `docker compose up -d` so the API picks them up.

---

## 5. Architecture conventions and extension points

### Backend (`backend/app/`)

| Need | Do this |
|---|---|
| **New algorithm** (parser, chunker, retriever…) | Add a `Component` subclass with `@register_component` in `app/components/<stage>/<name>.py`. It needs a frozen `ComponentMeta` (id `<stage>.<name>`, summary, pros, cons, license, egress, latency, cost, phase, requirements) and a Pydantic `Params` model in which **every field has a default** and constraints (`ge`, `le`, `Literal`, `description`) drive the UI form. Optional `json_schema_extra`: `x-widget` (`textarea`, `number`), `x-label`, `x-enum-labels`. Add `content/components/<id>.md` for the Learn card. The registry contract test covers it automatically. |
| **New long operation** | Add a handler in `app/runs/handlers.py` registered in `default_handlers()` (or a new module), using `RunContext` helpers: `stage_started`, `progress`, `artifact`, `metric`, `token`, `stage_completed`. Update `PLANNED_KINDS` in `runs/manager.py`. |
| **Cache a stage output** | `ArtifactStore.make_key(kind, component_id, params, upstream_key, version)`, then `put_json` or `put_bytes`. **Bump `meta.version`** whenever a component's output changes, or stale cached results get served. |
| **LLM or embedding calls** | Go through `app/llm/`. Providers and models live in `llm/registry.yaml`; **never hard-code model IDs in code**. Use `factory.create_chat_model`, `ProviderRateLimiter.acquire` and `UsageStore.record`, and `ResponseCache`/`EmbeddingCache` (they key on content). Mark components that send data out with `Egress.CLOUD` or `PROVIDER_DEPENDENT`, so privacy mode can block them. |
| **LangGraph pipelines** (Phase 1 onward) | Graph nodes call registry components (keep components framework-agnostic). Emit UI events through `get_stream_writer()` and the event bridge. Keep techniques white-box: intermediate values are shown in the UI. |
| **Database schema change** | Edit `app/storage/models.py`, then `docker compose exec api alembic revision --autogenerate -m "<change>"`. Review the generated file. Migrations run automatically at startup. Use `UTCDateTime` for timestamps. |
| **New endpoint** | Add a router in `app/api/routes_*.py`, include it in `main.py`, and use Pydantic response models. **Then run `cd frontend && npm run gen:api`** (with the backend running) and add aliases in `core/api/types.ts`. |
| **Errors** | Raise domain exceptions; `main._register_error_handlers` maps them to 404, 400 or 422. |

### Frontend (`frontend/src/app/`)

- Standalone components, signals, `OnPush`, zoneless, and the new control flow (`@if`/`@for`). Use `input()`/`model()`, not decorators.
- **Data loading:** `httpResource` (stable in Angular 22) for reads; `ApiClient` (`core/api/api-client.ts`) plus `firstValueFrom` for actions. Show errors with `errorMessage()`.
- **Live runs:** `RunEventsService.stream(runId)` together with the pure reducer `reduceRunEvent` (`core/run-view.ts`). Display with `<app-run-monitor>`.
- **Settings forms:** `<app-schema-form [schema] [(value)]>`, driven by the registry's `params_schema` and `defaults`.
- **Markdown:** `<app-markdown-doc path="stages/x">` (uses `marked`, bound to `[innerHTML]` so Angular sanitizes it). Never use `bypassSecurityTrust*`. **Don't reintroduce `ngx-markdown`** (it breaks `ng serve`).
- **Styling:** Material 3 system tokens (`--mat-sys-*`) plus app tokens in `styles.scss` (`--app-ingestion`, `--app-query`, `--app-evaluation`, `--app-ok`…). Support light and dark mode and phone widths. Fonts and icons are self-hosted; don't add CDN links.
- **Stage catalogue:** `core/stages.ts`. Slugs must match the backend's `LAB_STAGES` and `content/stages/*.md`, and a test enforces this.
- **Lab pages:** replace the `PhasePlaceholder` in a stage's Playground or Compare tab when its phase arrives.

---

## 6. Commands

```bash
# Stack
docker compose up -d --build            # API :8000 (hot reload), Chroma :8001
docker compose logs api --tail 50
cd frontend && npm start                # http://localhost:4200

# Backend checks (always inside the container)
docker compose exec api pytest -q                        # unit + API tests
docker compose exec api pytest -q tests/unit/test_x.py   # narrow first
docker compose exec api pytest -m integration            # real Ollama
docker compose exec api sh -c "ruff format . && ruff check . && mypy app scripts"
docker compose exec api python -m scripts.smoke_providers [--ping]
docker compose exec api python -m scripts.try_parser parser.pdfplumber finance ['{"param": 1}']  # elements + fact survival

# Frontend checks
cd frontend
npm run test:ci                  # Vitest unit tests
npx playwright test              # e2e (backend must be up; starts ng serve if needed)
npx ng build                     # production build and budgets
npm run format                   # prettier
npm run gen:api                  # regenerate API types (backend running)

# Dependencies
cd backend && uv add <pkg> && uv lock && cd .. && docker compose build api && docker compose up -d
```

**Full check before every commit:** backend `ruff` + `mypy` + `pytest`, frontend `test:ci` + `ng build`. Add `playwright test` at phase end, or when the UI changed.

---

## 7. Testing standards

- Every component gets unit tests with fixture inputs and asserts its invariants. Metric maths (RRF, MMR, MRR, nDCG…) is tested against hand-computed values.
- Pipelines and graphs are tested with LangChain fake chat models (no network). Anything needing Ollama or keys is marked `@pytest.mark.integration`.
- Each phase's **Demo** becomes a Playwright test in `frontend/e2e/phase<N>.spec.ts`.
- Bundled golden sets (`samples/goldsets/`) drive regression checks of the baseline recipe from Phase 1 on.

---

## 8. Known gotchas (learned the hard way)

- **"Outdated Optimize Dep" / blank pages in `ng serve`** after adding or removing an npm package: stop the server, `rm -rf frontend/.angular/cache`, restart.
- **`openapi-typescript` needs TypeScript 5** but the project uses 6. It runs through `npx` in `npm run gen:api`; don't add it as a dev dependency.
- **SSE endpoint types:** `RunEvent` only appears in OpenAPI because `routes_runs.py` declares it in `responses=`. Keep doing that for new streamed models.
- **Ruff import sorting:** the local `alembic/` folder makes ruff treat `alembic` as first-party, hence `known-third-party` in `pyproject.toml`.
- **mypy with LangChain:** pass `model_name=` to `ChatGroq` (the `model=` alias trips the pydantic plugin).
- **Docker Desktop may be stopped** after a reboot: `open -a Docker`, wait for `docker info`.
- **`BrokenPipeError`** when piping a script into `head` is harmless.
- **Gemini model IDs change often:** use the `gemini-flash-latest` alias. Groq and Gemini models are discovered live once a key exists.
- **`uv add` on the host** tries to sync for macOS and fails. Use `uv add --no-sync <pkg>`, then rebuild the image.
- **Samples are deterministic and committed.** After changing `scripts/samples/`, run `python -m scripts.generate_samples` in the container. `test_samples.py` fails if the committed files are stale. Re-import the sample in the UI, because new bytes mean a new document.
- **Thinking models and `max_tokens`:** `gemma4:e4b` reasons silently by default, and those tokens count against `max_tokens`. It can use the whole budget and return an empty answer. The generator's `reasoning` param (default `off`) controls this through `ChatOllama(reasoning=…)`, and the gateway flags `finish_reason == "length"`. With reasoning off, a local answer takes about 25–70 s on this CPU. E2E tests rely on the temperature-0 response cache.
- **Parser heuristics and the cache:** parsed output is cached by component version. After changing a parser's or transform's logic, bump its `meta.version`, or the lab keeps showing old results.
- **MarkItDown 0.1.9** can strip namespaces from DOCX XML while pre-processing math; `parser.markitdown` guards against it. Re-check the guard when upgrading MarkItDown.
- **Docling** loads about 1–2 GB of models on first use (cached in the `hf-cache` volume) and takes several seconds per page. Its test is marked `integration`.
- **E2E and samples:** `phase1.spec.ts` re-uploads the manual's bytes and then removes them, which deletes the imported manual sample. Later tests should import samples through `page.request.post('/api/samples/<id>/import')` rather than relying on UI state.
- **Playwright and `mat-select`:** the outlined field's floating label intercepts clicks. Open it with `focus()` + `Enter`, inside `expect(...).toPass()`.
- **Fields with defaults are optional in the generated TS types** (`Chunk.pages`, `Slot.params`, `ChunkMetrics.flags`…). Use `?.` / `?? []` in templates, or `ng build` fails with TS2532.
- **Fuzzy matching is unsafe for short quotes:** `partial_ratio` matched "Q3 331.2" to "338.3 331.2". The matcher requires an exact match below 24 normalised characters; keep golden quotes long enough to be distinctive.
- **Tokenizers download on first use** (a few hundred KB each, into the `hf-cache` volume). Unit tests use the `gemini` (approximate) tokenizer to stay offline; real-tokenizer tests are `integration`.
- **Chunk spans mean "what is embedded".** Small-to-big chunkers widen `text` into `meta["window"]`; propositions keep the passage span. New chunkers must follow this or the diagnostics lie (ADR 0006).
- **Screenshots of long pages:** the app scrolls inside its own container, so `fullPage: true` captures only the viewport. Set a tall viewport first (see `shot()` in `e2e/phase3.spec.ts`).
- **LLM chunk techniques on local gemma4** take about 30–60 s per call (the contextual enricher sends the whole document each time). Use `only_chunks` / `max_passages` to keep experiments small.
- **Placing parsed text on the page (ADR 0007):** never trust a parser's own reading order, and never use an order-preserving diff to align it. pypdf fuses two-column lines and reads tables column by column. `core/geometry.py` matches tokens to same-text words anywhere on the page and lets spatial reading cost choose (Viterbi). An element box for a fused line spans the gutter and is wrong; word boxes stay right.
- **Tuning that alignment:** the unplaced cost must exceed two page-wide jumps (it is 9), or a scrambled table's cells get skipped rather than placed. Word extractors and parsers split tight table cells differently (pdfplumber "1987-04-12Denver", pypdf "5.4%6.1%", sometimes reversed), hence the slice/union fallback. Ignore punctuation-only words when reporting "missed" words. Low confidence means "short repeated token, placed by proximity".
- **Compare layout:** result views keep a fixed set of top-level `.row` wrappers and set `host: { '[class.as-rows]': 'compact()' }` (`display: contents`), so the Compare grid's subgrid lines A and B up. Conditional blocks at the top level break the alignment, so wrap them in a row.
- **`ng-content select` only matches static attributes:** `slot="a"` projects, `[attr.slot]` inside `@for` does not. Keep projected forms alive with `[hidden]` rather than `@if`.
- **Selection by span, not index:** chunk numbers differ between configurations. A text span is comparable only when both sides share a parsed key, so share it only then.

---

## 9. Git conventions

- Branch `main`. Commit at milestones (`Phase N (wip): …`), at handoffs, and at phase end (`Phase N: …`).
- Every commit message ends with:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  ```
- Never commit `.env`, `data/`, caches or build output (`.gitignore` covers them). Check with `git status --short` before committing.
- Don't push or rewrite history unless the user asks.
