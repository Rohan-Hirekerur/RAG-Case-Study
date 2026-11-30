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

The naive pipeline uses a **recursive character splitter**: 800 characters with 100 characters of overlap, breaking at blank lines, then line breaks, then spaces. The Inspector shows every chunk with its pages and a size histogram. Look for chunks that start in the middle of a table, or that mix the running header with body text. The lab later showed that this splitter also leaves two finance headings ("Chair's statement", "Risks and uncertainties") stranded at the end of the previous chunk.

## In the lab

The **Playground** runs one chunker, plus optional enrichers, on a parsed document, then diagnoses the result:

- **Evidence containment**: the share of gold evidence quotes that sit whole inside a single chunk. Quotes the parser already lost are counted separately, so the number isolates what chunking lost. Questions that need several quotes are checked for whether those quotes share a chunk.
- **Tokens per embedder tokenizer**: chunk sizes counted with the real tokenizer of bge-small, MiniLM, multilingual-e5, nomic, OpenAI's cl100k, or an approximation for Gemini. The histogram draws the model's limit, and chunks past it are flagged with the exact text the model never sees.
- **Split tables**: a table cut mid-row, or split into pieces whose rows have lost the header. A table split *between* rows with its header repeated is reported but not flagged.
- **Orphan headings**: chunks that end with a heading, separating it from the text it introduces.

The views draw chunk boundaries over the text and over the page. On the page every parsed word takes its chunk's tint, for any PDF parser, so a fixed-size cut inside a table row shows exactly where it falls (on the finance table, between "Energy" and "Systems"). Click any chunk to compare `text` (what the LLM sees) with `embed_text` (what is vectorised). For the semantic chunker, the **distance curve** shows every sentence boundary, the threshold and each cut. The **Compare** tab runs two configurations side by side, metric by metric and quote by quote.

### What the samples show

All runs below use pdfplumber, so the tables survive parsing.

| Chunker | Finance containment | Finance table | Orphan headings (finance / HR) | HR tables split |
|---|---|---|---|---|
| Fixed, 200 characters | 5/8 | cut mid-row | 1 / 0 | 2 |
| Fixed, 500 characters | 7/8 | cut mid-row | 0 / – | – |
| Recursive, 800 characters (naive) | 7/8 | whole | 2 / 1 | 1 |
| Sentence groups | 7/8 | rows without header | 3 / 1 | 2 |
| Semantic (95th percentile) | 7/8 | whole | 0 / 0 | 2 |
| **Structure-aware (hybrid, 400 tokens)** | **7/8** | **whole** | **0 / 0** | **0** |

The eighth finance quote ("Q3 331.2") exists only in the chart, so no chunker can contain it after a text parser. Findings:

- Only structure-aware chunking keeps the segment table, its caption and its footnote in one chunk. The multi-hop question that needs both a table row and the footnote is answerable from a single chunk only there.
- Measuring the same structure-aware chunks with MiniLM's tokenizer flags one chunk over its 256-token limit: 319 characters (355 with the breadcrumb added), including the Cloud Services row, would never be embedded. The chunker sized chunks for bge-small (512), so the chunker and the embedder must share a tokenizer.
- HR's two multi-hop questions combine a policy with an employee record from another section. No chunker puts them together; that is retrieval's job (Phase 5).

### Enrichers

- **Breadcrumb** (free): the table chunk's `embed_text` starts with `Halcyon Ridge Industries plc > Segment performance`.
- **Contextual summary** (one LLM call per chunk): gemma4 wrote *"Halcyon Ridge Industries plc - Segment performance: Detailed revenue and operating margin breakdown by business segment for FY2025."* in about 60 s on this CPU, most of it spent reading the whole document. That is why prompt caching matters at scale.
- **Propositions** turned "Total revenue for FY2025 was $1,284.6 million, up 9.2%" into three facts, rewriting "FY2025" as "Fiscal Year 2025". The quote no longer matches word for word, and containment fell from 7/8 to 6/8. Precise, but no longer the source's own words.

### Things to try

1. Fixed windows on the finance report, then structure-aware. Watch the table flag clear in the Text and Page views.
2. Structure-aware with the tokenizer set to MiniLM, then click the flagged chunk to see the struck-through tail.
3. Semantic chunking with each threshold method. Note how every method finds *some* cuts, even within one section.
4. Parent–child: containment looks perfect because the LLM gets the parent, but the split-table check shows the embedded children have rows without the header.
