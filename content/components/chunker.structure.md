---
title: Structure-aware (hierarchical / hybrid)
phase: 3
---

# Structure-aware chunking

Chunks along the parser's typed elements instead of the raw text.

- **Hierarchical** makes one chunk per paragraph, list item or table, with the headings above it attached to the front.
- **Hybrid** also splits elements that are over `max_tokens`: prose at sentence boundaries, and tables between rows with the header row repeated on every piece. It then merges small neighbours from the same section, up to the limit.

Sizes are counted with the embedding model's own tokenizer, so nothing is silently truncated. The modes follow Docling's `HierarchicalChunker` and `HybridChunker`. They work on our element list, so they run after any parser, not only Docling.

**Use it when** documents have headings and tables: annual reports, manuals, policies.

**Watch out for** the parser: structure that the parser didn't recover can't be respected. After pypdf there are no table or heading elements, so this behaves like paragraph packing. Choose pdfplumber or Docling first.
