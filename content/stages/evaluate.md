---
title: Evaluate & Compare
number: 12
group: evaluation
phase: 9
summary: Measure every stage against known answers, and find where the evidence was lost.
---

# Evaluate and compare

## What this stage does

Evaluation scores the pipeline against a **golden set**: questions with known answers, evidence quotes and key facts. It measures each stage, not just the final answer, so you can see which stage lost the evidence.

## Metrics by stage

| Stage | Metric | Question it answers |
|---|---|---|
| Parse | Fact survival | Did the key facts come through intact? |
| Chunk | Evidence containment | Does one chunk contain the whole answer? |
| Retrieve / rerank | Hit@k, recall@k, MRR, nDCG | Was the right passage found, and how high did it rank? |
| Context | Evidence kept | Did it survive the token budget? |
| Generate | Faithfulness, answer relevancy, correctness | Is the answer supported, on topic and right? |
| Cite | Citation precision and recall | Do citations exist, and do they support the claims? |
| Operations | Latency per stage, tokens, cost, quota | Can we afford to run this at scale? |

## Comparing fairly

Different parsers and chunkers produce different chunks, so evaluation can't depend on chunk IDs. Gold items anchor on evidence quotes and key facts instead: a passage counts as relevant if it contains them. As a result, a parser that scrambles a table correctly fails retrieval, and the evaluation shows it.

## The failure funnel

For each question, the playground checks whether the evidence survived each step: parsed → contained in a chunk → retrieved → kept after reranking → in the final context → used correctly in the answer. Summed across a golden set, this shows where a pipeline leaks.

## Judges have biases

Faithfulness and relevancy are scored by an LLM judge. Judges favour longer answers and answers in their own style. The playground shows the judge's prompt and reasoning, and suggests using a judge from a different model family than the generator.

## In the naive baseline (Phase 1)

Pick one of a sample's golden questions in the Inspector and the query is scored automatically:

- **Hit@k** and **MRR** use the evidence matcher. A chunk counts only if it contains the gold evidence quote; scrambled text doesn't count.
- **Key facts in the answer** is a cheap, judge-free correctness check.
- **The evidence funnel** shows at which stage the evidence was first lost: parsed text, a single chunk, the top k, the prompt, the cited sources.

In the finance table demo, every step reads 0/1 and the evidence was lost at Load & Parse.

## In the lab (Phase 9)

You'll get a leaderboard of pipeline recipes, a quality-against-latency chart, one-stage-at-a-time comparisons, and the failure funnel. Each result drills down to the individual question's trace.
