---
title: Dense top-k
phase: 1
---

# Dense top-k

The question is embedded with the same model as the chunks, and the k nearest chunks are returned.

**Strong at** paraphrases and synonyms.

**Weak at** exact identifiers, part numbers and rare names. It always returns k results, even when none are relevant; `min_score` drops weak hits.
