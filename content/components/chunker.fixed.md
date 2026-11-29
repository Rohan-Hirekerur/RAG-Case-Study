---
title: Fixed-size windows
phase: 3
---

# Fixed-size windows

Cuts the text every `size` characters, or every `size` tokens of the chosen embedding model's tokenizer, and repeats `overlap` units between neighbours. It ignores words, sentences, headings and tables.

**Use it when** you want a baseline to compare other chunkers against, or for uniform text such as logs.

**Watch out for** table rows and numbers cut in half. In the lab, the finance segment table is cut mid-row ("Ene|rgy Systems") and the split-table check flags it. Measuring in tokens guarantees the embedder reads every chunk in full; measuring in characters does not.
