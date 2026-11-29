---
title: Retrieve
number: 6
group: query
phase: 5
summary: Find candidate passages. Dense, keyword and hybrid search fail in different, predictable ways.
---

# Retrieve

## What this stage does

The retriever returns the passages most likely to contain the answer. Its goal is **recall**: the right passage must be somewhere in the candidate list, because later stages can only reorder what they receive.

## Main approaches

| Approach | How it works | Strong at | Weak at |
|---|---|---|---|
| Dense top-k | Nearest vectors to the query | Paraphrases, meaning | Exact IDs, rare terms |
| Score threshold | Keep only results above a similarity cut-off | Avoiding junk results | Thresholds don't transfer between models |
| MMR (maximal marginal relevance) | Trade relevance against diversity | Avoiding near-duplicate results | May drop a second relevant passage |
| BM25 keyword search | Term frequency statistics | Part numbers, names, legal terms | Synonyms, paraphrases |
| Hybrid (dense + BM25) | Merge both result lists (reciprocal rank fusion or weighted scores) | The robust enterprise default | Tuning the balance |
| Metadata / access filters | Restrict by source, date or permission | Precision, security | Over-filtering hides answers |
| Parent-document / sentence window | Match small units, return their surroundings | Precise match with full context | Larger prompts |

## Enterprise example

A field technician asks, "Torque spec for bracket XJ-4500-B?". Dense search returns passages about brackets in general, because to an embedding model "XJ-4500-B" is just noise. BM25 matches the exact part number.

Hybrid search with reciprocal rank fusion gets both the conceptual and the exact match.

## In the naive baseline (Phase 1)

The naive pipeline uses **dense top-5**: it embeds the question and returns the five nearest chunks. With a golden question selected, each hit is marked *contains the evidence* or *no evidence*. This is how Hit@k and MRR are computed.

## In the lab (Phase 5)

You will see ranked results with scores, highlighted on the original pages, and how much different strategies' results overlap. Each strategy is scored with recall@k and MRR against questions with known answers.
