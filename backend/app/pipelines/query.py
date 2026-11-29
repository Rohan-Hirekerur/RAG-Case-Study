"""The naive query graph: retrieve → build context → generate → cite → evaluate.

Stages the naive pipeline doesn't use (query transformation, reranking, guardrails) still emit
a 'skipped' event, so the Inspector shows all twelve stages and says when each one arrives.
"""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.components.base import (
    CitationResult,
    CitationStrategy,
    ContextBuilder,
    ContextResult,
    GenerationResult,
    RetrievalResult,
    Retriever,
)
from app.components.generators.llm import LLMGenerator
from app.core.config import PipelineConfig
from app.core.documents import Chunk, ParsedDocument
from app.core.events import EventType
from app.eval.funnel import evaluate_item
from app.eval.goldsets import GoldItem
from app.eval.matcher import is_relevant
from app.pipelines.bridge import emit, emit_metric, emit_token, skip_stage, stage
from app.pipelines.deps import IngestKeys, PipelineDeps, query_embedder_and_store


class QueryState(TypedDict, total=False):
    question: str
    config: dict[str, Any]
    keys: IngestKeys
    gold_item: GoldItem | None
    parsed: ParsedDocument | None
    chunks: list[Chunk] | None
    retrieval: RetrievalResult
    context: ContextResult
    generation: GenerationResult
    citations: CitationResult
    evaluation: dict[str, Any] | None


def _config(state: QueryState) -> PipelineConfig:
    return PipelineConfig.model_validate(state["config"])


def build_query_graph(deps: PipelineDeps) -> CompiledStateGraph[Any, Any, Any, Any]:
    async def query_transform(state: QueryState) -> dict[str, Any]:
        skip_stage("query-transform", "Naive RAG sends the question to the retriever unchanged.", 5)
        return {}

    async def retrieve(state: QueryState) -> dict[str, Any]:
        cfg, keys = _config(state), state["keys"]
        retriever = deps.create(cfg.query.retriever, Retriever)
        embedder, store = query_embedder_and_store(deps, cfg.ingest)
        async with stage("retrieve", component=cfg.query.retriever.id):
            result = await retriever.retrieve(
                state["question"],
                embedder=embedder,
                store=store,
                collection=keys.collection,
                cache=deps.embedding_cache,
            )
            gold = state.get("gold_item")
            hits = []
            for hit in result.hits:
                row = hit.model_dump(mode="json")
                if gold and gold.evidence:
                    row["relevant"] = is_relevant(hit.text, gold.evidence)
                hits.append(row)
            emit(
                EventType.STAGE_ARTIFACT,
                "retrieve",
                {
                    "retriever": cfg.query.retriever.id,
                    "params": cfg.query.retriever.params,
                    "collection": keys.collection,
                    "query_text": result.query_text,
                    "query_vector_preview": result.query_vector_preview,
                    "embed_ms": result.embed_ms,
                    "search_ms": result.search_ms,
                    "hits": hits,
                    "judged": bool(gold and gold.evidence),
                },
            )
            emit_metric("retrieve", "hits", len(result.hits))
            if result.hits:
                emit_metric("retrieve", "top_score", result.hits[0].score)
        return {"retrieval": result}

    async def rerank(state: QueryState) -> dict[str, Any]:
        skip_stage("rerank", "Naive RAG keeps the retriever's order.", 6)
        return {}

    async def build_context(state: QueryState) -> dict[str, Any]:
        cfg = _config(state)
        builder = deps.create(cfg.query.context, ContextBuilder)
        generator = deps.create(cfg.query.generator, LLMGenerator)
        citer = deps.create(cfg.query.citation, CitationStrategy)
        async with stage("context", component=cfg.query.context.id):
            context = builder.build(state["question"], state["retrieval"].hits)
            messages = generator.build_messages(state["question"], context, citer.instructions())
            emit(
                EventType.STAGE_ARTIFACT,
                "context",
                {
                    "builder": cfg.query.context.id,
                    "tokens": context.tokens,
                    "budget": context.budget,
                    "items": [i.model_dump(mode="json") for i in context.items],
                    "dropped": context.dropped,
                    "messages": messages,
                    "prompt_tokens_estimate": sum(len(m["content"]) for m in messages) // 4,
                },
            )
            emit_metric("context", "context_tokens", context.tokens, "tokens")
            emit_metric("context", "sources", len(context.items))
        return {"context": context}

    async def generate(state: QueryState) -> dict[str, Any]:
        cfg = _config(state)
        generator = deps.create(cfg.query.generator, LLMGenerator)
        citer = deps.create(cfg.query.citation, CitationStrategy)
        resolved = deps.gateway.resolve(generator.p.provider, generator.p.model)
        async with stage(
            "generate",
            component=cfg.query.generator.id,
            provider=resolved.provider,
            model=resolved.model,
            egress=resolved.egress,
        ) as timer:

            async def on_token(text: str) -> None:
                emit_token("generate", text)

            async def on_reasoning(text: str) -> None:
                emit_token("generate", text, channel="reasoning")

            result = await generator.generate(
                state["question"],
                state["context"],
                citer.instructions(),
                deps.gateway,
                on_token,
                on_reasoning,
            )
            warning = None
            if result.hit_token_limit:
                warning = f"The model stopped at the {generator.p.max_tokens}-token limit" + (
                    " before writing any answer. Its reasoning used the whole budget: "
                    "turn reasoning off or raise max_tokens."
                    if not result.text.strip()
                    else ", so the answer may be cut off. Raise max_tokens."
                )
            elif not result.text.strip():
                warning = "The model returned an empty answer."
            timer.cached = result.cached
            emit(
                EventType.STAGE_ARTIFACT,
                "generate",
                {
                    "provider": result.provider,
                    "provider_name": resolved.provider_name,
                    "model": result.model,
                    "egress": resolved.egress,
                    "answer": result.text,
                    "latency_ms": result.latency_ms,
                    "ttft_ms": result.ttft_ms,
                    "input_tokens": result.input_tokens,
                    "output_tokens": result.output_tokens,
                    "cached": result.cached,
                    "temperature": generator.p.temperature,
                    "max_tokens": generator.p.max_tokens,
                    "reasoning_mode": generator.p.reasoning,
                    "reasoning": result.reasoning,
                    "finish_reason": result.finish_reason,
                    "hit_token_limit": result.hit_token_limit,
                    "warning": warning,
                },
            )
            if result.ttft_ms is not None:
                emit_metric("generate", "ttft_ms", result.ttft_ms, "ms")
            if result.output_tokens and result.latency_ms and not result.cached:
                emit_metric(
                    "generate",
                    "tokens_per_s",
                    round(result.output_tokens / (result.latency_ms / 1000), 1),
                    "tok/s",
                )
        return {"generation": result}

    async def cite(state: QueryState) -> dict[str, Any]:
        cfg = _config(state)
        citer = deps.create(cfg.query.citation, CitationStrategy)
        async with stage("cite", component=cfg.query.citation.id):
            result = citer.postprocess(state["generation"].text, state["context"])
            emit(
                EventType.STAGE_ARTIFACT,
                "cite",
                {**result.model_dump(mode="json"), "coverage": round(result.coverage, 3)},
            )
            emit_metric("cite", "citation_coverage", round(result.coverage, 3))
            emit_metric("cite", "invalid_citations", len(result.invalid_numbers))
        return {"citations": result}

    async def guardrails(state: QueryState) -> dict[str, Any]:
        skip_stage("guardrails", "No input or output guards run in the naive pipeline yet.", 8)
        return {}

    async def evaluate(state: QueryState) -> dict[str, Any]:
        gold = state.get("gold_item")
        if gold is None:
            skip_stage(
                "evaluate",
                "Pick one of the sample's golden questions to score retrieval and the answer.",
            )
            return {"evaluation": None}
        async with stage("evaluate", gold_item=gold.id):
            context = state["context"]
            cited = {c.number for c in state["citations"].citations if c.valid}
            parsed, chunks = state.get("parsed"), state.get("chunks")
            result = evaluate_item(
                gold,
                canonical_text=parsed.canonical_text if parsed else None,
                chunk_texts=[c.text for c in chunks] if chunks is not None else None,
                retrieved_texts=[h.text for h in state["retrieval"].hits],
                context_texts=[i.text for i in context.items],
                cited_texts=[i.text for i in context.items if i.number in cited],
                answer=state["generation"].text,
                abstained=state["citations"].abstained,
            )
            payload = {"gold_item": gold.model_dump(mode="json"), **result.model_dump(mode="json")}
            emit(EventType.STAGE_ARTIFACT, "evaluate", payload)
            for name in ("hit_at_k", "mrr", "key_fact_recall"):
                value = getattr(result, name)
                if value is not None:
                    emit_metric("evaluate", name, round(value, 3))
        return {"evaluation": payload}

    graph = StateGraph(QueryState)
    steps = [
        ("transform_query", query_transform),
        ("retrieve_chunks", retrieve),
        ("rerank_hits", rerank),
        ("build_context", build_context),
        ("generate_answer", generate),
        ("check_citations", cite),
        ("run_guardrails", guardrails),
        ("evaluate_answer", evaluate),
    ]
    previous = START
    for name, node in steps:
        graph.add_node(name, node)
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile()
