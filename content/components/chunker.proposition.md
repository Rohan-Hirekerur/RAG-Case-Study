---
title: LLM propositions
phase: 3
---

# Proposition chunking

From *Dense X Retrieval* (Chen et al., 2023). An LLM rewrites each passage as a list of atomic, self-contained facts, with pronouns resolved and subjects named, and every fact becomes a chunk. Passages come from the structure-aware chunker. Only the first `max_passages` are rewritten, because each one is an LLM call.

**Use it when** experimenting with retrieval granularity on high-value factoid content.

**Watch out for** facts the LLM drops, merges or invents. The chunk text is no longer the source's own words, so quotes stop matching word for word and audits get harder. It is slow, and it sends the document to the provider unless you use Ollama.
