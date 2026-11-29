---
title: LLM contextual summary
phase: 3
---

# Contextual retrieval

Anthropic's *Contextual Retrieval* (2024). For each chunk, an LLM reads the whole document and writes one or two sentences situating the chunk, and these are prepended before embedding. Anthropic reported 35% fewer retrieval failures from contextual embeddings alone, and 49% when contextual BM25 was added.

Each call carries the whole document, so at scale it is only affordable with provider prompt caching. Here `max_chunks` caps the calls, `only_chunks` targets specific ones, and the response cache makes reruns free.

**Use it when** chunks lose their subject, period or entity once separated from the document.

**Watch out for** cost, latency (about 30–60 s per chunk on local gemma4), wrong generated context, and the document leaving the machine with a cloud provider.
