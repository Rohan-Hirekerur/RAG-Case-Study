---
title: Cite
number: 10
group: query
phase: 7
summary: Link every claim to its source, then verify the link. Unverified citations are decoration.
---

# Cite

## What this stage does

Citations connect each claim in the answer to the passage that supports it, so users can check the answer and auditors can trace it. A good citation system also **verifies** citations instead of trusting the model.

## Main approaches

| Approach | How it works | Strength | Weakness |
|---|---|---|---|
| Inline markers | Number the passages; the model writes [1], [2]; check the numbers exist | Simple, works with any model | A real marker can still point at the wrong passage |
| Structured quotes | The model returns JSON: each sentence with source IDs and an exact supporting quote; quotes are checked against the source text | Verifiable, precise highlights | Needs a model that follows structured output reliably |
| Post-hoc attribution | After generation, match each sentence to the most similar passage | Works with any model, no prompt changes | Similar is not the same as supporting |

## Why verification matters

Models produce plausible citations. A marker can point to a passage on a related topic that does not actually support the claim. Checking quotes against the source text, or asking a judge model whether the passage supports the sentence, turns citations into evidence.

## Enterprise example

An internal audit samples assistant answers and finds that 12% of citations point to passages that don't support the claim. Switching to structured quotes with automatic verification makes those failures visible at answer time, flagged before the user sees them.

## In the naive baseline (Phase 1)

The naive pipeline asks the model to cite sources as `[n]`, then checks every marker against the numbered sources in the prompt. Click a citation chip to jump to its source. A valid marker only proves that the source was in the prompt, not that it supports the claim.

In the finance demo, the wrong answer is cited just as confidently as a right one would be.

## In the lab (Phase 7)

Clicking a citation opens the source page with the supporting span highlighted. Citation precision and recall are measured for each strategy.
