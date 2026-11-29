---
title: Sentence groups
phase: 3
---

# Sentence groups

Splits the text into sentences with a rule-based splitter (it knows abbreviations such as "e.g." and never splits decimals such as "18.4%"). It then packs whole sentences into chunks of up to `max_chars`, and repeats `overlap_sentences` at the start of the next chunk.

**Use it when** the text is narrative prose: policies, letters, FAQs.

**Watch out for** headings left alone at the end of a chunk (the orphan-heading check flags these), and table rows treated as separate sentences.
