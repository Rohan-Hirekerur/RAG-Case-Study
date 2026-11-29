# ADR 0004: Content-keyed stage outputs, and runs with event streams

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Users change one setting at a time and compare the results. Recomputing parse, chunk and embed on every change would be slow on a CPU-only machine and would burn free-tier quotas. Long operations also need live progress in the browser that survives reconnects.

## Decision

- **Artifacts.** Each stage output is stored on disk under a key hashed from its upstream key, component id, component version and parameters, with an index row in SQLite (`ArtifactStore`). Unchanged upstream work is reused, and the keys form a lineage graph.
- **Runs.**
  - Every long operation is a run: `POST /api/runs` returns a run id.
  - `GET /api/runs/{id}/events` streams typed `RunEvent`s over server-sent events. Each event's `seq` increases by one with no gaps.
  - Events are kept in memory while the run is active and written to SQLite in batches. Late subscribers and reconnecting browsers (`Last-Event-ID`) get a replay of what they missed, then live events.
  - Runs keep going if the browser disconnects, can be cancelled, and are marked failed if the server restarts mid-run.
- **Caches.** Provider responses (temperature 0) and embeddings are cached by content hash in a separate SQLite file, which is safe to delete.

## Consequences

- Comparisons and repeated demos are cheap, and replays can work offline (Phase 10).
- Event volume per run is bounded by what the handlers emit; token events dominate in generation runs.
- Changing a component's behaviour requires bumping its `meta.version`, or the cache serves stale outputs.
