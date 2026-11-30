# ADR 0007: Word-level page geometry for every parser, and a shared Compare layout

- **Status:** Accepted
- **Date:** 2026-11-30

## Context

- Page overlays drew each element's `bbox`. Only pdfplumber, Docling, RapidOCR and (partly) the vision parser report boxes, so pypdf, the naive baseline, had no overlay. Even where boxes existed, they were per element: a fixed-size cut in the middle of a paragraph could only paint the whole paragraph as "split".
- Parsers emit text in their own order. pypdf follows the PDF's content stream, which can fuse the two columns of a page into one line or read a table column by column. A box for such a fused "line" would span the gutter and cover both columns.
- Compare tabs stacked two long settings forms above two result cards whose rows (tiles, flags, views) started at different heights, so A and B were hard to compare.

## Decision

### Geometry

- **Extract words once per file, independent of the parser.** pdfplumber's `extract_words` gives every word on each text-layer page with its box. The result is cached as a `page_words` artifact keyed by the file hash.
- **Align any parser's text to those words without assuming shared order** (`app/core/geometry.py`). Per page, each canonical token (normalised: lower case, digits, letters, `%`, decimal points) may match any word with the same text. A Viterbi pass picks the most readable sequence of boxes: the next word on a line or the start of a line just below costs little, other jumps cost `log(1 + distance / line height)`, and leaving a token unplaced costs 9. That is more than two page-wide jumps, so a scrambled table's cells are still placed, with low confidence. Distinctive tokens anchor the path; repeated ones ("2025", "the", "9.7%") are resolved by their neighbours.
- **Clean-up passes:** double claims move to the nearest unclaimed word with the same text. Tokens matching no whole word are placed on a proportional slice of a longer word (pdfplumber fuses tight cells: "1987-04-12Denver") or on the union of two or three words, in either order for pairs (pypdf fuses cells, sometimes in reverse: "5.4%6.1%"). Both are low confidence.
- **Report honestly:** each placed word carries `high` or `low` confidence. `unplaced` lists parsed text with no word on its page (OCR text on scans, rewritten vision-model wording), and `missing` lists words on the page the parser never produced (punctuation-only words ignored).
- **Cache per (parse, file):** a `geometry` artifact keyed by the parsed key plus the file hash, served page by page at `GET /api/documents/{id}/geometry/{parsed_key}?page=N`.
- **Word mode is the default page view.** `PageView` draws words coloured by element (parse lab) or by chunk (chunk lab, through `wordPaint`). It shows missed words dashed and can draw the reading-order path. Pages without a text layer fall back to the parser's own element boxes, and an Elements toggle keeps the old view.

### Compare layout

- `app-compare-settings` holds both forms and collapses them to one-line summaries (`slotSummary`: the component's name plus only the parameters changed from defaults) when a comparison starts. The forms stay alive while hidden.
- Results join one CSS grid: each side's card is a `subgrid` spanning the same rows, and the result component's host becomes `display: contents` in compact mode, so its fixed set of row wrappers become the grid's items. Rows therefore line up whatever each side's content.
- View, page, box mode and reading-order toggles are models bound to shared signals. Chunk selection is a text span, shared only when both sides chunked the same parsed document: offsets mean the same text only then.

## Consequences

- Every PDF parser gets an overlay, and the alignment shows parse damage directly. pypdf's reading path zig-zags across the finance table, and a fused two-column line maps to two strips, one per column (tested with a PDF that stores text across columns).
- On the samples, 99–100% of tokens are placed (pypdf finance 706/706, pdfplumber HR 675/675) in about 0.1 s per document after a 0.5 s word extraction, both cached.
- Remaining inaccuracy: short repeated tokens with no distinctive neighbours can be placed on the wrong instance. They are marked low confidence and drawn dotted. Scanned pages have nothing to align to.
- The geometry is reusable infrastructure: retrieval hits (Phase 5) and citations (Phase 7) can be highlighted on the page through the same endpoint.
- Result components must keep a fixed set of top-level row wrappers for the subgrid to line up. A new lab's result view should follow the same pattern (`.row` wrappers, `host: { '[class.as-rows]': 'compact()' }`).
- Office and HTML files still have no page geometry. Converting them to PDF (LibreOffice) is out of scope.
