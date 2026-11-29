# ADR 0006: Chunk spans mean "what is embedded", enrichers are an ordered list, and chunk diagnostics are parser- and chunker-agnostic

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Phase 3 adds seven chunkers with very different outputs:

- fixed windows, sentence groups and semantic chunks are contiguous slices of the text;
- structure-aware chunks join element texts and skip page furniture;
- small-to-big chunkers (sentence window, parent–child) embed a small unit but give the LLM a wider window;
- LLM propositions are new text that appears nowhere in the source.

It also adds enrichers that change only what is embedded. The lab has to diagnose every combination with the same metrics, show how each chunker decided, and feed the same result into ingest.

## Decision

- **A chunk's span covers what is embedded and retrieved.** `start`/`end` point at the unit that is matched. `text` (what the LLM sees) is usually that span. Small-to-big chunkers widen `text` to a window recorded in `meta["window"]`, and propositions keep the span of the passage they came from (`meta["derived"]`). Highlighting, split-table and coverage checks all use spans, so they describe retrieval, not presentation.
- **`text` and `embed_text` stay separate.** Enrichers (`Enricher.enrich(chunks, document, context)`) add to `embed_text` by default and record what they added in `meta["enrichment"][<id>]`. That keeps the LLM's context and citations faithful to the source and makes the difference inspectable.
- **Enrichers are an ordered list of slots.** `IngestConfig.enrichers: list[Slot]` follows the chunker. Each enricher's output is cached under a key chained from the previous one (`chunk_document`, mirroring `parse_document`). `IngestKeys.chunked` is the key the embedder reads. An empty list leaves earlier cache keys unchanged.
- **Chunkers may be asynchronous and may explain themselves.** `Chunker.achunk(document, context)` is what pipelines call (the proposition chunker uses the LLM gateway). A chunker can set `last_trace`, stored as a `chunk_trace` artifact beside its chunks: the semantic distance curve, or a log of LLM calls.
- **We wrote our own semantic and structure-aware chunkers.** The semantic chunker is about 100 lines, so the curve, threshold and every forced or merged cut can be returned. Docling's hierarchical and hybrid chunkers need a `DoclingDocument`, which only the Docling parser produces. Our structure-aware chunker implements the same two modes over our typed elements, so it works after any parser.
- **Sizes are counted in the embedder's tokens.** `app/core/tokenizers.py` loads the real tokenizers (Hugging Face `tokenizers`, `tiktoken`) for the embedders the app offers and reports the character offset where each model stops reading. Gemini has no public tokenizer and is approximated as four characters per token, which the UI labels.
- **Diagnostics depend only on spans, texts and the golden set** (`app/eval/chunk_metrics.py`): evidence containment (parse losses counted separately, multi-quote co-location), truncation, split tables (mid-row or headless pieces versus clean splits with a repeated header), orphan headings, coverage and overlap. They are returned as typed metrics plus human-readable flags.
- **Short quotes must match exactly.** While building containment we found that fuzzy `partial_ratio` matched "Q3 331.2" to ".3 331.2" (the end of "338.3 331.2") with a score of 93. Normalised quotes under 24 characters now count only on an exact match; their fuzzy score is still shown, capped below the threshold.

## Consequences

- A new chunker gets every diagnostic, the overlay, the page view and the Compare tab for free, as long as its spans follow the rule above.
- The context builder (Phase 6) must deduplicate small-to-big chunks that share a window (`meta["parent_id"]`, `meta["window"]`).
- Chunk sizes and the embedder must share a tokenizer. The lab shows a chunk sized for bge-small (512) losing 319 characters under MiniLM (256). Phase 4's embedders should expose their tokenizer id so the default stays in step.
- LLM enrichers and propositions cost one call per chunk or passage, so each has a cap (`max_chunks`, `only_chunks`, `max_passages`) and the UI estimates the calls before a run. On local gemma4 a contextual summary takes about 60 s; repeat runs replay from the response cache.
- Recipes still swap components only by file: `recipes/structured.yaml` (pdfplumber, structure-aware hybrid, breadcrumb) is the first alternative to `naive`.
