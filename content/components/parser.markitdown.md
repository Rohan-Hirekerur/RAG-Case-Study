---
title: MarkItDown (Office and HTML to Markdown)
phase: 2
---

# MarkItDown (Office and HTML to Markdown)

Microsoft's MarkItDown converts Word, PowerPoint, Excel and HTML to Markdown using the structure the format already stores: real headings, lists and tables, with one page per slide. For PDFs it uses pdfplumber to line up words into tables, and falls back to plain pdfminer text.

**Use it when** sources are Office files, wikis or intranet pages. Their structure is explicit, so you don't need layout analysis.

**Watch out for** PDFs: there are no headings or element types and no OCR, and on the finance sample it takes longer than pdfplumber alone. With no boxes, nothing can be highlighted on a page, and images and charts are dropped.
