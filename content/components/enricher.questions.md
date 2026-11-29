---
title: Hypothetical questions
phase: 3
---

# Hypothetical questions

An LLM writes `questions` questions each chunk answers. They are appended to `embed_text` (or replace it, in "questions only" mode), which moves the chunk's vector towards the way users phrase questions. It is the ingestion-time mirror of HyDE.

**Use it when** question wording and document wording differ a lot: tables, terse specifications, FAQs.

**Watch out for** questions the LLM didn't think of, and the loss of the chunk's own wording in "questions only" mode.
