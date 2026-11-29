---
title: Embed
number: 3
group: ingestion
phase: 4
summary: Turn passages into vectors. The model decides what "similar" means for your documents.
---

# Embed

## What this stage does

An embedding model maps each chunk to a vector, a list of a few hundred to a few thousand numbers. Passages with similar meaning end up close together, and a question is embedded the same way so the nearest passages can be found.

## Why it matters

The embedding model defines similarity for your corpus:

- **Domain vocabulary**: a general model may not know that "EBITDA margin" and "operating profitability" are related.
- **Exact identifiers**: part numbers such as XJ-4500-B carry little meaning, and dense vectors often miss them. That is why keyword search is kept alongside vectors.
- **Languages**: an English-only model fails on a question asked in German.
- **Asymmetry**: many models expect a prefix such as "query:" or "passage:". Forgetting it quietly lowers quality.
- **Token limits**: text past the model's limit is silently cut off.
- **Cost and footprint**: dimensions times vectors times 4 bytes adds up fast. Ten million chunks at 1,024 dimensions is about 41 GB before any index overhead.

## Main approaches

| Option | Examples | Notes |
|---|---|---|
| Small local models | all-MiniLM-L6-v2, bge-small, e5-small | Fast on CPU, free, private; lower ceiling |
| Larger local models | bge-m3, nomic-embed-text | Better quality and longer inputs; slower on CPU |
| Hosted APIs | Gemini, Voyage, Jina, Cohere | Strong quality and free allowances; text leaves your network |
| Sparse / keyword | BM25, SPLADE | Exact terms and IDs; combined with dense vectors in hybrid search |

## Enterprise example

An HR knowledge base serves employees in five countries, and the first model chosen is English-only. Questions in Spanish retrieve unrelated English passages, and the system answers from them confidently. A multilingual model fixes retrieval without changing any other stage.

## In the naive baseline (Phase 1)

The naive pipeline embeds each chunk locally with **bge-small-en v1.5** (384 dimensions) through FastEmbed and ONNX Runtime. No text leaves the machine. Queries get bge's instruction prefix; documents don't. Vectors are cached by model and text, so re-ingesting is instant. The Inspector warns when a chunk is longer than the model's 512-token input limit, because the end of that chunk is silently cut off.

## In the lab (Phase 4)

You will see the same chunks mapped in 2-D under different models, with your question plotted among them. You'll compare top results between models, see each model's typical score range (which is why fixed similarity thresholds don't transfer), and estimate storage at enterprise scale.
