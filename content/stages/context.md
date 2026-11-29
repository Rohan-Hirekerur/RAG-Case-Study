---
title: Build Context
number: 8
group: query
phase: 6
summary: Choose, order and trim what the model sees. The prompt is a budget, and position matters.
---

# Build context

## What this stage does

The context builder turns the ranked passages into the prompt. It decides how many passages fit the model's token budget, in what order, with what labels (so they can be cited), and whether to compress them.

## Why it matters

- **Budget**: every model has a context limit, and cost and latency grow with prompt size.
- **Position**: models attend best to the start and end of long prompts and can overlook the middle (the "lost in the middle" effect).
- **Duplicates** waste budget, and contradictory passages confuse the model.
- **Labels**: without stable source IDs, the model cannot cite reliably.

## Main approaches

| Technique | Idea |
|---|---|
| Token-budget packing | Add passages in rank order until the budget (minus room for the answer) is used |
| Ordering | By score, by document order (reads naturally), or best-first-and-last to counter lost-in-the-middle |
| Near-duplicate removal | Drop passages too similar to ones already included |
| Compression | Keep only the sentences relevant to the question, using embeddings or an LLM |
| Source-tagged formatting | Wrap each passage with an ID, title and page for citation |

## Enterprise example

A finance assistant switches to a model with a smaller context window, and the configuration still packs ten passages. The gold passage is the ninth, so it is silently truncated, and quality drops on exactly the hardest questions.

Budget-aware packing, plus a "dropped passages" log, makes the cause visible.

## In the naive baseline (Phase 1)

The naive pipeline writes the retrieved chunks as numbered sources (`[1] (page 3)` and the text), best first, within a 2,000-token budget. Token counts are approximate (four characters per token). The panel shows the budget bar and the exact final prompt sent to the model.

## In the lab (Phase 6)

A token budget bar shows the system prompt, each passage, the question and the space reserved for the answer. A viewer shows the final prompt, coloured by source, along with the passages that were dropped and why.
