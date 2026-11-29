---
title: Simple numbered packing
phase: 1
---

# Simple numbered packing

Chunks are written as numbered sources (`[n] (page p)` followed by the text), in rank order, until the token budget is used. The numbers are what the model cites.

**No de-duplication or reordering:** overlapping chunks waste budget, and the most relevant source isn't moved to where models pay the most attention. Phase 6 adds both.
