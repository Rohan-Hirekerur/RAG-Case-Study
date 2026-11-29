---
title: Index / Vector DB
number: 4
group: ingestion
phase: 4
summary: Store vectors for fast search. Index settings trade recall for speed and memory.
---

# Index / Vector database

## What this stage does

The index stores every chunk's vector, text and metadata (source, page, section, access level) so the nearest neighbours of a question can be found in milliseconds, even across millions of chunks.

## Why it matters

Exact search compares the question with every vector. That is perfectly accurate but slow at scale.

Approximate nearest-neighbour (ANN) indexes such as HNSW, IVF and product quantization are fast, but they can miss true neighbours. Their settings decide how often that happens:

- **HNSW**: `M` and `ef_construction` set the graph's quality; `ef_search` sets how hard each query looks.
- **IVF**: `nlist` sets how many clusters there are, and `nprobe` how many are searched.
- **Quantization**: shrinks vectors 4–32×, at some cost in accuracy.

The database also decides how **metadata filters** behave (pre-filter or post-filter), whether **hybrid** keyword-plus-vector search is built in, and the operational features enterprises need: access control, encryption, backups and multi-tenancy.

## Main options

| Database | Typical fit |
|---|---|
| Chroma | Simple embedded or server store; prototypes and small deployments |
| Qdrant / Weaviate / Milvus | Dedicated vector databases with filtering, hybrid search and quantization at scale |
| pgvector (Postgres) | Teams that already run Postgres and want one database |
| OpenSearch / Elasticsearch | Existing search infrastructure, with BM25 and vectors together |
| Pinecone and cloud services | Fully managed; no infrastructure work, but data is hosted by the vendor |
| FAISS / LanceDB | Libraries and embedded stores for custom pipelines |

## Enterprise example

A support platform scales from 50,000 to 20 million chunks and keeps its prototype's index settings. Latency stays low, but recall quietly drops. Answers get vaguer, and nobody connects it to the index until ANN results are measured against exact search.

## In the naive baseline (Phase 1)

The naive pipeline stores the vectors in **Chroma** with cosine distance (an HNSW index). The collection name is derived from every upstream setting, so a different parser, chunker or embedder builds a new index instead of mixing incompatible vectors.

## In the lab (Phase 4)

The Index Lab plots recall against latency and memory for different index types and settings, using a public benchmark. You'll also see how metadata filters, such as per-department access, change results.
