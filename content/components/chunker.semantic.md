---
title: Semantic (embedding distance)
phase: 3
---

# Semantic chunking

Embeds every sentence together with `buffer_size` neighbours, computes the cosine distance between consecutive sentences, and cuts wherever the distance rises above a threshold. The threshold comes from the document's own distance curve:

| Method | Threshold |
|---|---|
| Percentile | the *n*th percentile of the distances (default 95) |
| Standard deviation | mean + *k* σ (default 3) |
| Interquartile range | mean + *k* × IQR (default 1.5) |
| Gradient | the *n*th percentile of the curve's gradient (default 95) |

Segments over `max_chunk_chars` are split at their widest gap; ones under `min_chunk_chars` are merged across their narrowest gap. The lab draws the curve, the threshold line and every cut.

**Use it when** text has no reliable structure but does change topic, as in transcripts and long narratives.

**Watch out for** the cost (one embedding per sentence) and its relative threshold: every document gets about the same share of cuts, even a uniform one. Independent benchmarks (e.g. Chroma's 2024 chunking evaluation) found it rarely beats a well-tuned recursive splitter.
