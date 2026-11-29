---
title: Generate
number: 9
group: query
phase: 7
summary: Write the answer from the context. The model choice changes faithfulness, refusals, speed and cost.
---

# Generate

## What this stage does

The language model reads the instructions, the context passages and the question, and writes the answer. The prompt template sets the rules: answer only from the sources, cite them, and say "I don't know" when the sources don't contain the answer.

## Why it matters

Given identical context, models differ in:

- **Faithfulness**: do they stick to the sources, or fill gaps from training data?
- **Abstention**: do they admit when the answer isn't in the context?
- **Instruction following**: do they keep the citation format?
- **Speed and cost**: time to first token, tokens per second, and price per million tokens.
- **Data handling**: does the provider keep or train on your prompts? Can the model run on your own hardware?

## Options in this playground

| Option | Notes |
|---|---|
| Local models through Ollama (Gemma 4) | Private, free, offline; slow on a CPU-only laptop |
| Groq (free tier) | Very fast open-weight models; daily request limits |
| Google Gemini (free tier) | Strong, multimodal; free-tier prompts may be used to improve Google products |
| OpenRouter free models | Many open models through one API; tight daily limits |
| GitHub Models, Hugging Face | Free prototyping allowances |

## Enterprise example

A pilot runs on a large hosted model with excellent results. Legal then rules that HR data may not leave the company network, and the team must move to a local model.

Run on the same context, the local model is less faithful on multi-part questions. The fix is in earlier stages: better reranking and smaller, cleaner context help the smaller model more than the larger one.

## In the naive baseline (Phase 1)

The naive pipeline sends the prompt to a chat model through the provider gateway. **Auto** picks the first configured free cloud tier (Groq, then Gemini) and falls back to local Ollama (`gemma4:e4b`). Tokens stream into the panel as they arrive. Temperature-0 answers are cached, so repeating a question costs no quota. The panel shows whether the text left the machine.

## In the lab (Phase 7)

Several models answer the same context side by side, with live streaming, latency, token counts, faithfulness scores and data-policy labels. A built-in unanswerable question shows which models hallucinate.
