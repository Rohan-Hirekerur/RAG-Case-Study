---
title: Figure handling
phase: 2
---

# Figure handling

Parsers that find figures (Docling, and pdfplumber for embedded images) leave a `[Figure]` placeholder with a box. This transform decides what text the figure contributes:

- **Keep** the placeholder, so chunks show where a figure was.
- **Drop** it, which removes noise in image-heavy documents.
- **OCR** the figure region: reads printed labels locally. It's skipped when the parser already extracted text inside the figure.
- **Vision-LLM caption**: a description plus every label and value, one model call per figure (capped).

**Watch out for** captions you can't verify: a caption is the model's reading of the figure, not the source.
