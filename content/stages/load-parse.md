---
title: Load & Parse
number: 1
group: ingestion
phase: 2
summary: Turn files into text and structure. Tables, columns, images and scans are where most information is lost.
---

# Load & Parse

## What this stage does

A parser reads a file (PDF, Word, PowerPoint, HTML, an image) and produces the text the rest of the pipeline will see. Good parsers also keep the structure: headings, reading order, tables as rows and columns, and figures with their captions.

Whatever the parser misses is invisible to every later stage.

## Why it matters

PDFs store characters at positions on a page, not sentences in order. A simple text extractor reads them in storage order:

- **Two-column pages** interleave their columns.
- **Tables** turn into a run of numbers with no headers.
- **Charts and scanned pages** produce no text at all.
- **Repeated headers and footers** pollute every passage.
- **Hidden text** can carry a prompt injection. White-on-white text is invisible to a human reader but not to a text extractor.

## Main approaches

| Approach | How it works | Strong at | Weak at |
|---|---|---|---|
| Plain text extraction (pypdf) | Reads the PDF text layer in storage order | Speed, simplicity, permissive license | Tables, columns, images, scans |
| Layout heuristics (pdfplumber) | Uses character positions and ruling lines | Simple tables, word coordinates | Borderless or merged-cell tables |
| ML layout models (Docling) | Detects titles, tables and figures, and rebuilds table structure (TableFormer) | Complex tables, reading order | Slower on CPU |
| OCR (RapidOCR) | Recognizes text in page images | Scanned pages | Accuracy, losing structure |
| Vision language model | Sends the page image to a multimodal LLM | Charts and diagrams, described in words | Cost, speed, sending data to a provider |

## Enterprise example

A bank's analysts ask, "What was EMEA operating margin in 2025?" The figure sits in a segment table with merged header cells.

A plain text parser emits the numbers without their row and column labels, so retrieval never finds a passage that says "EMEA" next to the right figure. The model then answers confidently from the wrong cell.

The fix is not a bigger model. It is a parser that preserves the table, plus a check that every number in the answer appears in the sources.

## In the naive baseline (Phase 1)

The naive pipeline uses **pypdf**, which reads the text layer in the order the file draws it. Open the *Load & Parse* panel in the Pipeline Inspector and compare the text with the PDF:

- In the finance sample, the segment table looks normal on the page. But its cells are stored out of reading order, so pypdf returns a jumble of labels and numbers.
- In the manual sample, the scanned troubleshooting page comes back empty, with a warning.
- In the HR sample, a prompt injection hidden in white text appears in plain sight.

The Evaluate panel then shows that the evidence for the table question was **lost here**, before any later stage had a chance.

## In the lab (Phase 2)

You will see each parser's output beside the original page, with boxes for every element it detected. You'll compare two parsers word by word, and measure **fact survival**: the share of known key facts that come through the parser intact.
