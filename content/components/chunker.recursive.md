---
title: Recursive character splitter
phase: 1
---

# Recursive character splitter

The recursive splitter tries the largest natural break first: blank lines, then line breaks, then spaces, then single characters. It stops at whatever keeps each chunk under `chunk_size`, and overlaps neighbours by `chunk_overlap` characters.

**Use it when** you need a predictable default for prose.

**Watch out for** tables and lists that are cut in half, and the fact that the size is in characters, not the embedding model's tokens.
