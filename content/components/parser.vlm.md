---
title: Vision LLM (page images)
phase: 2
---

# Vision LLM (page images)

This parser renders chosen pages to images and asks a multimodal model to transcribe each one as Markdown. The prompt asks for tables as Markdown tables and for every chart's values as `label value` lines. With no pages named, it picks the most visual pages: scans, pictures and charts. Other pages are read with pdfplumber.

`auto` uses Gemini's free tier when a key is set, then OpenRouter, then **gemma4 on Ollama**, which reads images locally. A local page takes one to two minutes on this CPU.

**Use it when** the answer lives in a chart, a diagram or a hard scan that no text parser can read.

**Watch out for** hallucination: an invented number looks exactly like a real one, and there are no boxes to check it against. Calls are slow and use up quota, so the page cap is strict. Unless you use Ollama, page images leave the machine, so privacy mode blocks cloud providers.
