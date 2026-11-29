---
title: bge-small-en v1.5 (FastEmbed, local)
phase: 1
---

# bge-small-en v1.5 (FastEmbed, local)

A 33M-parameter English embedding model, quantised to about 67 MB and run with ONNX Runtime on the CPU. It produces 384-dimension vectors, normalised for cosine similarity.

**Query prefix:** bge was trained with an instruction in front of queries (*"Represent this sentence for searching relevant passages: "*). Turning it off usually lowers retrieval quality a little; the Phase 4 lab measures by how much.

**Limits:** the model truncates input after 512 tokens and is English only.
