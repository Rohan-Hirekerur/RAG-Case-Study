---
title: RapidOCR (scanned pages)
phase: 2
---

# RapidOCR (scanned pages)

RapidOCR runs PaddleOCR's text detection and recognition models on ONNX Runtime. Pages are rendered to images, each text line is found and read, and every line gets a box and a confidence score. Lines are then put back into reading order by the same heuristics pdfplumber uses.

By default, only pages **without a usable text layer** are OCR'd, and the rest are read with pdfplumber. That's the usual production setup: OCR is slow and lossy, so use it only where nothing else works.

**Use it when** some pages are scans, photos or faxes.

**Watch out for** recognition errors in numbers (`0`/`O`, `1`/`l`, dropped decimal points), because they silently change facts. Check the confidence column, raise the DPI for small print, and remember that a scanned table comes back as loose lines with no grid.
