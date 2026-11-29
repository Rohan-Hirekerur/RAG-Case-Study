# ADR 0005: Parsers build typed elements, transforms are an ordered list, and the Parse Lab reuses ingest's cache

- **Status:** Accepted
- **Date:** 2026-11-29

## Context

Phase 2 adds five parsers with very different shapes:

- pdfplumber is positional heuristics.
- Docling is an ML layout model with optional OCR, and also reads Office and HTML.
- RapidOCR reads page images.
- The vision-LLM parser makes network calls to a model.
- MarkItDown reads Office and HTML formats.

It also adds post-processing steps (table format, header and footer removal, figure handling). Each one should be a separate thing a user can switch on and compare. A lab must show the result of any combination quickly, measure it, and let the same result feed the full pipeline.

## Decision

- **One way to build a parsed document.** Every parser and transform builds its output with `DocumentBuilder`. It joins elements with a blank line and pages with a blank line, computes every element's character span, and tracks the heading path (`section_path`). Tables keep their grid (`Element.table: TableData`) as well as their rendered text. OCR elements carry a confidence, and headings carry a level.
- **Formats are declared.** `Parser.formats` lists the file types a parser reads. The registry exposes it, so the UI disables parsers that can't read the selected file, and `check_format` rejects a mismatch by content, not by file name.
- **Parsers may be asynchronous.** `Parser.aparse(data, filename, context)` is what pipelines call. The default runs `parse` in the single CPU worker slot and records `compute_s`, the time spent working without the time spent waiting for the slot. The vision-LLM parser overrides `aparse` and uses the `LLMGateway` from `ParseContext` (rate limits, usage counters and the temperature-0 response cache all apply), plus a progress callback.
- **Transforms are an ordered list of slots.** `IngestConfig.transforms: list[Slot]`, applied after the parser and before the chunker. Each transform's output is cached under a key chained from the previous step's key (`parse_document`), so changing the last transform reuses the parse and every earlier transform. An empty list leaves Phase 1 cache keys unchanged.
- **The lab is a run, sharing ingest's cache.** The `parse` run kind runs `parse_document` in a one-node LangGraph graph, the same function ingest uses. So a lab run warms the ingest cache, and the other way round. Its typed result (`ParseLabResult`, also at `GET /api/runs/{id}/parse-result`) carries the metrics:
  - seconds per page;
  - element and source counts;
  - tables with a grid;
  - fact survival against the golden set;
  - hidden-text flags, each saying whether the parser passed that text on.
- **Hidden text is scanned independently of the parser.** pdfplumber reads the character colours, sizes and positions once per file, and the result is cached by file hash. The lab then checks whether the chosen parser's output contains each flagged run.

## Consequences

- Phase 3 chunkers can rely on typed elements, section paths and table grids, whatever parser ran.
- Adding a transform means adding one component; the UI form, caching and lineage come for free. Its order in the UI is a list in the frontend (`TRANSFORM_ORDER`).
- Parse results computed before a heuristic change are stale, so components must bump `meta.version` whenever their output changes (this happened for every Phase 2 parser during development).
- The vision-LLM parser's cost is bounded by its page cap, and repeat runs replay from the response cache. Without a cloud key it runs on local gemma4: correct, but one to two minutes per page.
- Docling and PyTorch add about 2 GB to the image and a few hundred MB of models in the `hf-cache` volume. RapidOCR's models are baked into the image.
