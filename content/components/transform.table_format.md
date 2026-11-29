---
title: Table format
phase: 2
---

# Table format

Once a parser has recovered a table as a grid, the text it contributes is a choice:

| Format | Looks like | Trade-off |
|---|---|---|
| Markdown | `\| Cloud Services \| 412.6 \| 18.4% \|` | Compact and explicit; LLMs read it well |
| HTML | `<tr><td>Cloud Services</td>…` | Most explicit; about twice the tokens |
| Flattened | `Cloud Services 412.6 18.4%` | What plain extraction gives; headers are lost |
| One sentence per row | `Segment: Cloud Services; Operating margin FY2025: 18.4%.` | Every row stands alone, even after chunking splits the table |

**Use** Markdown by default, and row sentences for long tables that chunking will split.

**Watch out for** literal matching. Row sentences reword the table, so quotes copied from the page (including this lab's evidence quotes) no longer match word for word, even though the facts are all there.
