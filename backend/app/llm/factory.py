"""Create LangChain chat models for any provider in the catalogue."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from app.llm.catalog import ProviderConfig


class UnsupportedProviderError(ValueError):
    pass


def create_chat_model(
    provider: ProviderConfig,
    model_id: str,
    *,
    ollama_base_url: str,
    temperature: float = 0.0,
    max_tokens: int | None = None,
    timeout: float = 90.0,
    reasoning: bool | None = None,
) -> BaseChatModel:
    """Build a chat model. Retries are disabled here: the provider layer owns retry policy.

    ``reasoning`` switches a thinking model's hidden reasoning on or off (None keeps the model's
    default). Only Ollama exposes it as a simple switch; other providers ignore it for now.
    """
    api_key = provider.api_key()
    match provider.kind:
        case "ollama":
            from langchain_ollama import ChatOllama

            ollama_kwargs: dict[str, Any] = {
                "model": model_id,
                "base_url": ollama_base_url,
                "temperature": temperature,
                "client_kwargs": {"timeout": timeout},
            }
            if max_tokens is not None:
                ollama_kwargs["num_predict"] = max_tokens
            if reasoning is not None:
                ollama_kwargs["reasoning"] = reasoning
            return ChatOllama(**ollama_kwargs)
        case "groq":
            from langchain_groq import ChatGroq

            return ChatGroq(
                model_name=model_id,
                api_key=api_key,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                max_retries=0,
            )
        case "google_genai":
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                model=model_id,
                google_api_key=api_key,
                temperature=temperature,
                max_output_tokens=max_tokens,
                timeout=timeout,
                max_retries=0,
            )
        case "openai_compatible":
            from langchain_openai import ChatOpenAI

            if not provider.base_url:
                raise UnsupportedProviderError(f"Provider '{provider.id}' has no base_url")
            return ChatOpenAI(
                model=model_id,
                base_url=provider.base_url,
                api_key=api_key,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                max_retries=0,
                default_headers=provider.headers or None,
            )
        case _:
            raise UnsupportedProviderError(
                f"Provider '{provider.id}' ({provider.kind}) does not offer chat models"
            )


def message_text(message: Any) -> str:
    """Plain text of a chat message whose content may be a string or a list of content blocks."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return str(content)
