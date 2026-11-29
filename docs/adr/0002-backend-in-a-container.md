# ADR 0002: Run the backend in a Linux container

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

The development machine is an Intel Mac (x86_64). Current releases of `torch` (2.15), `onnxruntime` (1.32) and `pymupdf` (2.2) no longer publish macOS x86_64 wheels. Docling, sentence-transformers, FastEmbed and Chroma's default embedding function all depend on these packages. Pinning old versions natively would be fragile and would drift from current documentation.

## Decision

- The backend runs only in a `python:3.12-slim` container through Docker Compose, with the source bind-mounted and `uvicorn --reload`.
- `uv.lock` is resolved for Linux only (`[tool.uv] environments`). PyTorch will come from the CPU-only wheel index when it is added.
- Ollama stays native on the host; containers reach it at `http://host.docker.internal:11434`.
- The Angular frontend runs natively (`npm start`) and proxies `/api` to the container.

## Consequences

- Backend tests, lint and migrations run inside the container: `docker compose exec api pytest`.
- For code completion and debugging, attach VS Code Dev Containers to the `api` service.
- The Docker VM needs about 8 GB of RAM, shared with Ollama on a 16 GB machine. Local models are kept small, and models are loaded lazily and evicted when idle.
- The same image runs on any Linux host, which keeps later deployment simple.
