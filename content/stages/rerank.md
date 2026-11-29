---
title: Rerank
number: 7
group: query
phase: 6
summary: Reorder candidates with a slower, more accurate model. Cheap recall first, precise ranking second.
---

# Rerank

## What this stage does

Retrieval is tuned for recall and speed. A reranker then reads the question and each candidate **together** and rescores them, so the best passages rise to the top before the context is built.

## Why it matters

Embedding similarity compares two vectors computed separately. A cross-encoder reranker sees the question and the passage at the same time, so it can tell "the policy applies to contractors" apart from "the policy does not apply to contractors".

The usual pattern is to retrieve 20–50 candidates cheaply, rerank them, and keep the top 3–8.

## Main approaches

| Option | Examples | Trade-off |
|---|---|---|
| None | — | Fastest; relies on retrieval order |
| Local cross-encoders | ms-marco-MiniLM, bge-reranker, mxbai-rerank | Large quality gains; tens to hundreds of ms on CPU |
| FlashRank | Tiny ONNX rerankers | Very fast; smaller gains |
| Reranking APIs | Jina, Voyage, Cohere | Strong quality, free allowances; text leaves your network |
| LLM reranking | Ask an LLM to order the candidates | Flexible reasoning; slow and costly |

## Enterprise example

A compliance team searches policies where negation matters. Without reranking, the passage stating an exception ranks seventh and gets cut from the prompt. A cross-encoder moves it to first place, and the answer correctly notes the exception.

## In the naive baseline (Phase 1)

The naive pipeline keeps the retriever's order. The Inspector shows this stage as skipped.

## In the lab (Phase 6)

A slope chart shows how each passage moves between the retriever's ranking and the reranker's, with the latency the reranker adds and the change in ranking quality.
