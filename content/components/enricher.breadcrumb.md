---
title: Section breadcrumb
phase: 3
---

# Section breadcrumb

Prefixes every chunk's `embed_text` with the document title and heading path, for example `Halcyon Ridge Industries plc > Segment performance`. A chunk that says "it grew 10.9%" gains the subject it never names. It is free, local and deterministic.

**Use it when** a structure-aware parser has found headings. It is the cheapest enrichment there is.

**Watch out for** documents without headings (nothing to add after pypdf), and the extra tokens counting against the embedder's limit.
