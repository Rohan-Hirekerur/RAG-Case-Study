---
title: Query Transform
number: 5
group: query
phase: 5
summary: Rewrite or expand the question before searching. Questions and answers rarely look alike.
---

# Query transformation

## What this stage does

Before searching, the system can change the question. It can rewrite it, split it, generalise it, or replace it with a **hypothetical answer** to search with.

## Why it matters

A question ("Who approves travel over the limit?") and the passage that answers it ("Expenses above €5,000 require written sign-off from a director…") use different words and even different grammar. Searching with the raw question can miss the passage.

## Main approaches

| Technique | Idea | Good for | Watch out for |
|---|---|---|---|
| Rewrite | Clean up and clarify the question | Vague or chatty questions | Changing the meaning |
| Conversational condense | Fold earlier chat turns into a standalone question | Follow-ups like "and in 2024?" | Dropping context |
| Multi-query | Generate several phrasings, search with each, merge the results | Recall on ambiguous questions | More searches and LLM calls |
| **HyDE** (hypothetical document embeddings) | Have an LLM write a plausible answer, then search with that | Bridging question and answer wording | Hallucinated details steering the search |
| Step-back | Ask a more general question first | Questions needing background principles | Extra latency |
| Decomposition | Split a multi-part question into sub-questions | Comparisons and multi-hop questions | Error propagation between steps |
| Self-query filters | Pull structured filters (year, department) out of the question | Precise, metadata-rich corpora | Wrong filters exclude the answer |
| Hypothetical questions (index side) | At ingestion, generate the questions each chunk answers, and search those | Matching question to question | Extra ingestion cost |

## Enterprise example

Employees ask an HR assistant short, informal questions like "can I carry over leave?". The policy text says "unused annual entitlement may be transferred to the following leave year up to a maximum of five days".

HyDE writes a policy-style hypothetical answer, which lands right next to the real clause.

## In the naive baseline (Phase 1)

The naive pipeline sends the question to the retriever **unchanged**. The Inspector shows this stage as skipped, so you can see where rewriting, HyDE or decomposition would slot in.

## In the lab (Phase 5)

You will see the question, its hypothetical answer, and the gold passage plotted on the same embedding map, along with the generated query variants. You'll also see how each technique changes retrieval scores.
