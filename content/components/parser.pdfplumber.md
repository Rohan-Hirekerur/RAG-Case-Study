---
title: pdfplumber (layout heuristics)
phase: 2
---

# pdfplumber (layout heuristics)

pdfplumber reads every character with its position on the page. This parser groups characters into lines by height, splits lines at wide gaps, detects two-column pages, and reads the left column before the right. Tables are found from their ruling lines, and each one is kept as a grid.

Because reading order comes from where text **appears**, not from the order the file draws it, pdfplumber fixes the scrambled finance table that defeats pypdf.

**Use it when** documents are born-digital and their tables have visible lines. It's a cheap first upgrade from pypdf.

**Watch out for** borderless tables (try `Aligned text`, which also finds false tables), complex layouts, and scans. Embedded images become `[Figure]` placeholders, so the figure transform can OCR them. Chart labels come through as loose numbers with no link to their bars.
