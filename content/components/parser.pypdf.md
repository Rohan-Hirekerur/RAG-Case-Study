---
title: pypdf (text layer)
phase: 1
---

# pypdf (text layer)

pypdf reads the characters a PDF stores, page by page, in the order the file draws them. It does no layout analysis, table detection or OCR.

**Use it when** documents are born-digital, single-column prose, or as a fast baseline to measure better parsers against.

**Watch out for** tables, multi-column pages and scans. The page can look perfect while the text layer is out of order or empty. `extraction_mode: layout` keeps the visual spacing, which helps some tables and hurts two-column pages.
