---
title: The RAG map
summary: How a question becomes a grounded answer, and why the algorithm chosen at every stage matters.
---

# Retrieval-Augmented Generation, stage by stage

Retrieval-Augmented Generation (RAG) answers questions from your own documents. It finds the passages most likely to contain the answer, then asks a language model to answer from those passages and cite them.

That sounds like one step, but a production RAG system is a chain of about a dozen decisions. Each one can silently drop the information the answer needed, and the language model at the end cannot recover what never reached it.

## The two halves of a RAG system

**Ingestion** happens once per document:

1. **Load & parse** turns files into text and structure the system can read.
2. **Chunk** splits that text into passages small enough to search and to fit in a prompt.
3. **Embed** converts each passage into a vector that captures its meaning.
4. **Index** stores the vectors (and often keywords) so they can be searched quickly.

**Querying** happens for every question:

5. **Transform the query**, for example by rewriting it or writing a hypothetical answer to search with.
6. **Retrieve** the candidate passages.
7. **Rerank** them with a slower, more accurate model.
8. **Build the context**: choose, order and trim the passages the model will see.
9. **Generate** the answer with a language model.
10. **Cite** the passages that support each claim.
11. **Guard and govern**: check inputs, permissions and outputs before anything reaches the user.

**Evaluation** (stage 12) runs across everything: it measures each stage, so you can see which one is losing the evidence.

## Why the choices compound

Suppose each of six stages keeps 90% of the evidence it receives. Only 53% survives to the answer (0.9⁶ ≈ 0.53). Improving the weakest stage usually pays off more than switching to a larger language model.

For example, a parser that flattens a financial table into a jumble of numbers can't be rescued by a better embedding model. The figures needed for the answer are already gone.

## Types of RAG covered here

- **Naive RAG**: parse, chunk, embed, retrieve the top matches, generate. A useful baseline that breaks easily.
- **Advanced RAG**: adds query rewriting, hybrid keyword-plus-vector search and reranking.
- **Agentic RAG loops**: Corrective RAG grades what it retrieved and retries. Self-RAG checks its own answer. Adaptive RAG routes each question to the cheapest strategy that can answer it. Agentic RAG lets the model decide when and how to search.
- **GraphRAG**: builds a knowledge graph of entities and relationships, which helps with questions about themes across a whole document collection.

## How to use this playground

- **Pipeline Inspector**: upload a document, ask a question, and step through what the system sees at every stage.
- **Stage Labs**: change the algorithm used at one stage, compare two choices side by side, and read why the results differ.
- **Experiments**: score whole pipelines against a set of questions with known answers, and find where evidence gets lost.
- **Story Mode**: guided enterprise scenarios (a finance annual report, HR policies and records, a technical manual) that switch one stage at a time from the wrong choice to the right one.
