---
title: Parent–child (small-to-big)
phase: 3
---

# Parent–child chunking

Cuts the document into parents of up to `parent_chars`, then each parent into children of up to `child_chars`. Children are embedded and matched; the LLM receives the whole parent. This is LangChain's `ParentDocumentRetriever` and LlamaIndex's auto-merging pattern.

**Use it when** answers need surrounding context but questions are specific, as in policy and manual sections.

**Watch out for** several children of one parent filling the top-k with the same text (deduplicate by `parent_id`), and parents that cut across sections.
