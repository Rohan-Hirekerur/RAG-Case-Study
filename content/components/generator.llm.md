---
title: Chat model
phase: 1
---

# Chat model

It sends the system prompt (with the citation rule) and the user message (sources plus question) to a chat model chosen in the provider catalogue, and streams the answer back.

- **auto:** the first configured free cloud tier (Groq, Gemini, …), falling back to local Ollama.
- **Temperature 0:** answers are cached by prompt, so repeated questions cost no quota.
- **Egress:** cloud providers receive the question and the retrieved document text. Local Ollama keeps everything on the machine, but CPU generation takes a minute or more.
