---
title: Docling (ML layout + TableFormer)
phase: 2
---

# Docling (ML layout + TableFormer)

Docling, from IBM Research, renders each page and runs a layout model that labels regions as titles, paragraphs, lists, tables, pictures, captions, footnotes and page headers or footers. TableFormer rebuilds each table's grid, including merged header cells. OCR (RapidOCR here) fills in scans and text inside images. It also reads DOCX, PPTX, XLSX and HTML.

**Use it when** tables matter, the collection mixes born-digital and scanned pages, or you want typed elements, such as headings for structure-aware chunking or headers and footers to drop.

**Watch out for** speed and memory. On this CPU expect several seconds per page and 1–2 GB with the models loaded. The first run downloads a few hundred MB of models. Charts become a picture element: any labels inside are kept, but not which bar each belongs to.
