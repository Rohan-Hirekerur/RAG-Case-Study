# ADR 0001: Technology stack

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

The playground must show every RAG stage with swappable algorithms, stream intermediate results to a browser, and use free LLM and embedding services wherever possible. It is a single-user local application, but should stay deployable later.

## Decision

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 with Alembic on SQLite, server-sent events via sse-starlette. Dependencies are managed with uv.
- **Orchestration:** LangGraph for pipelines, especially the agentic loops (Corrective RAG, Self-RAG, Adaptive RAG). LangChain is used only for model integrations and text splitters.
- **RAG techniques:** written as our own white-box components rather than opaque framework retrievers, so every intermediate value (generated queries, HyDE documents, scores) can be shown.
- **Vector store:** a Chroma 1.5 server as the primary store, with exact NumPy search as a baseline and FAISS for the index lab. We supply the embeddings ourselves.
- **Frontend:** Angular 22 (standalone, zoneless, signals) with Angular Material 3. TypeScript types are generated from the backend's OpenAPI schema.
- **Models:** Ollama on the host for local and private use; Groq, Gemini, OpenRouter, GitHub Models and Hugging Face free tiers; Voyage, Jina and Cohere free allowances for embeddings and reranking.

## Consequences

- One language per tier and typed contracts end to end.
- Free tiers have tight daily limits, so the provider layer must rate-limit and cache (see ADR 0004).
- `llm-guard` is stale (last released May 2025, requires Python below 3.13), so guardrails are built as explicit pipeline components instead.
