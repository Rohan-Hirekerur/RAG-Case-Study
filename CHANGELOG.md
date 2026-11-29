# Changelog

One entry per phase, newest first. The checklist of what's done and what's next is in the [README](README.md#progress); the full design is in [docs/architecture.md](docs/architecture.md).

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
