---
title: Chunk
number: 2
group: ingestion
phase: 3
summary: Split documents into passages. Boundaries decide whether an answer arrives whole, in pieces, or not at all.
---

# Chunk

## What this stage does

Chunking splits the parsed text into passages ("chunks") that are searched and later placed in the prompt. Chunks can also be **enriched** before they are embedded. Common enrichments are a breadcrumb of section headings, a short LLM-written summary of where the passage sits in the document, or questions the passage answers.

## Why it matters

- **Too large**: one chunk mixes several topics, so its embedding is a blurry average. Embedding models also silently truncate text past their token limit.
- **Too small**: the answer is split across chunks, so no single passage contains it.
- **Wrong boundaries**: a table cut mid-row, or a heading separated from its section, loses meaning even at a good size.

## Main approaches

| Approach | How it works | Trade-off |
|---|---|---|
| Fixed size (characters or tokens, with overlap) | Cut every N units | Predictable, but ignores meaning and structure |
| Recursive | Split on paragraphs, then sentences, then words, until chunks fit | Good default; still blind to tables |
| Sentence groups | Group N sentences per chunk | Natural boundaries; uneven sizes |
| Structure-aware | Follow headings, list items and tables from the parser | Keeps tables and sections whole; needs a good parser |
| Semantic | Start a new chunk where consecutive sentences' meaning shifts | Topic-coherent; needs an embedding model; can be unstable |
| LLM propositions | An LLM rewrites text as small self-contained facts | Precise retrieval; expensive and slow |
| Parent–child / sentence window | Search small units, return their larger surrounding context | Precise matching plus enough context |

## Enterprise example

A technical manual's maintenance procedure has eight numbered steps, and step 5 carries a safety warning. A fixed 500-character splitter cuts between steps 4 and 5. A technician asking about the procedure gets steps 1–4, without the warning.

Structure-aware chunking keeps the whole procedure in one chunk. The parent–child approach searches individual steps but returns the entire procedure.

## In the naive baseline (Phase 1)

The naive pipeline uses a **recursive character splitter**: 800 characters with 100 characters of overlap, breaking at blank lines, then line breaks, then spaces. The Inspector shows every chunk with its pages and a size histogram. Look for chunks that start in the middle of a table, or that mix the running header with body text.

## In the lab (Phase 3)

You will see chunk boundaries drawn over the text and the page, and a size histogram against each embedding model's token limit. Warnings flag tables split across chunks. You'll also measure **evidence containment**: how often a known answer sits entirely inside one chunk.
