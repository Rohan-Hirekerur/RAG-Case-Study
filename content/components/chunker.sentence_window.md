---
title: Sentence window (small-to-big)
phase: 3
---

# Sentence window

Each sentence becomes its own chunk for embedding, so `embed_text` is one sentence. The text the LLM receives is that sentence with `window` sentences on either side. Matching is sharp and the answer still has context.

**Use it when** questions target single facts in dense prose, especially with a reranker.

**Watch out for** the number of vectors (one per sentence), and sentences that never name their subject ("It rose 10.9%"): on their own they match poorly. Neighbouring hits return overlapping windows, which the context builder has to deduplicate.
