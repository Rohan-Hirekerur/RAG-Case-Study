---
title: Header and footer removal
phase: 2
---

# Header and footer removal

Running headers, footers and page numbers repeat on every page, so they end up in every chunk and pull every embedding towards the same boilerplate. This transform drops elements the parser labelled as headers or footers (pdfplumber and Docling do this). It also drops lines at page edges that repeat across many pages, which works for parsers without labels, such as pypdf. Digits are masked before comparing, so "Page 3" and "Page 4" count as the same line.

**Watch out for** text you need. A per-page confidentiality label is "boilerplate" here, but Phase 8 needs it for access control, so it reads labels before this step. Body lines that differ only by a number can also match.
