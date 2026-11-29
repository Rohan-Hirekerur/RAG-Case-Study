---
title: Chroma (HNSW)
phase: 1
---

# Chroma (HNSW)

Chroma runs as a local server in its own container. We give it pre-computed vectors (no Chroma embedding function) and it builds an HNSW graph for approximate nearest-neighbour search.

**Distance:** cosine by default; `l2` and inner product are available. Scores shown in the Inspector are `1 − distance` for cosine.

**Trade-off:** HNSW is approximate. On large collections it can miss a true neighbour; the Phase 4 Index lab measures recall against exact search.
