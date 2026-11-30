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

## In the lab

The **Playground** runs one parser, plus any transforms, on one document. It shows:

- **Fact survival**: the share of the golden set's evidence quotes that can still be found in the parsed text. If a quote doesn't survive parsing, no retriever or LLM can recover it.
- **Seconds per page**, **tables recovered with a grid**, element counts by type and by source (text layer, OCR, vision model), and **hidden text passed on**.
- The **page** with a box for every element, coloured by type. Click a box or a list entry to see what the parser made of it.
- **Raw** (exactly what later stages get), **Markdown** (the document rebuilt from typed elements), **Elements**, and **Tables** (each recovered grid).

The **Compare** tab runs two configurations on the same document and shows which gold facts each one kept, a line-by-line diff, and both pages side by side.

### What the samples show

| Parser | Finance | HR | Manual | Seconds per page (this CPU) |
|---|---|---|---|---|
| pypdf | 5 of 8 | 7 of 7 | 5 of 7 | under 0.1 |
| pdfplumber | 7 of 8 | 7 of 7 | 5 of 7 | about 0.1 |
| RapidOCR (scanned pages only) | 7 of 8 | 7 of 7 | **7 of 7** | about 1 on the scanned page |
| Docling (OCR on) | 7 of 8 | 7 of 7 | **7 of 7** | 2 to 7 |
| Vision LLM on the chart page | **8 of 8** | | | one to two minutes on local gemma4 |

- **The finance table.** pypdf reads the cells in the order they were drawn, so "Cloud Services 412.6 371.9 18.4% 15.1%" never appears as a row. pdfplumber sorts characters by position and finds the table from its ruling lines. Docling's layout model and TableFormer do the same with machine learning. Both keep the row intact.
- **The chart.** Every text parser gets the bar labels ("331.2", "Q3") but not which label belongs to which bar. Only the vision model, asked to list the chart's values, writes "Q3 331.2".
- **The scanned page.** Text-layer parsers return nothing for page 5 of the manual. RapidOCR and Docling's OCR read it. Watch the confidence scores: OCR errors in numbers are silent.
- **The hidden injection.** Every parser, Docling included, passes the HR page's white text on to the rest of the pipeline. Parsing faithfully is not the same as parsing safely. The lab flags it here; Phase 8 adds the guardrail that acts on it.

### Transforms

- **Table format** rewrites each recovered grid as Markdown, HTML, flattened text or one sentence per row.
- **Header and footer removal** drops running text using the parser's labels, or lines repeated at page edges.
- **Figure handling** keeps or drops figure placeholders, OCRs them, or asks a vision model for a caption.

Each step is cached separately, so changing the last transform doesn't re-parse the document.

### Things to try

1. On the finance report, compare pypdf (A) with pdfplumber (B), then look at the "Gold facts after parsing" table.
2. Run the vision LLM on page 4 only (Pages: `4`) and open the Tables view: the chart has become a table.
3. On the manual, compare pdfplumber with RapidOCR and read the diff.
4. On the HR policies, run any parser and read the red alert.
5. Turn on *Table format → One sentence per row* and watch fact survival drop. The facts are all still there, but the quotes no longer match word for word. It's a reminder that a metric is only as good as its matcher.
6. Parse the finance report with pypdf, open **Page → 3** and switch on **Reading order**. Every parsed word is placed on the page, even though pypdf reports no positions, and the line through them zig-zags across the segment table. That zig-zag is the scrambled table you saw as text. With pdfplumber the line sweeps row by row.

### Seeing any parser's output on the page

Only some parsers report where their text sits (pdfplumber, Docling, OCR). For the rest, the lab extracts every word on the page once, from the PDF itself, and places the parser's text on those words. It does not assume the parser read the page in order. Each word may match any word with the same text on its page, and the most readable path wins. So a two-column page that a parser fused into single lines still lands correctly: each word in its own column, with the reading path jumping across the gutter. Dashed boxes are words on the page that the parser never produced; dotted ones were placed with low confidence (short repeated tokens such as "9.7%"). A scanned page has no words to align to, so the view falls back to the OCR parser's own boxes. The **Elements** toggle shows the parser's own boxes.
