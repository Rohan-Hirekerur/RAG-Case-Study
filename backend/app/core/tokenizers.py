"""Embedding-model tokenizers, so chunk sizes can be measured the way each model sees them.

Character counts are a poor proxy: the same 800 characters is about 180 WordPiece tokens of
English prose, but far more for numbers, tables or other languages. Every embedding model also
stops reading after a fixed number of tokens and *silently* drops the rest, so a chunk that is
too long is only partly searchable. This module counts tokens with each model's real tokenizer
and reports where truncation would cut.

Hugging Face tokenizers are downloaded once (a few hundred KB each) into the model cache. If a
tokenizer can't be loaded (offline, say), counting falls back to about four characters per
token and the result says it is approximate.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.documents import approx_tokens


class TokenizerSpec(BaseModel):
    id: str
    label: str
    model: str = Field(description="The embedding model this tokenizer belongs to")
    kind: Literal["huggingface", "tiktoken", "approx"]
    source: str = Field("", description="Hugging Face repo or tiktoken encoding")
    max_tokens: int = Field(description="Tokens the model reads before silently truncating")
    special_tokens: int = Field(0, description="Tokens the model adds itself, e.g. [CLS] [SEP]")
    note: str = ""


TOKENIZERS: dict[str, TokenizerSpec] = {
    spec.id: spec
    for spec in [
        TokenizerSpec(
            id="bge-small",
            label="bge-small-en v1.5 · WordPiece · 512",
            model="BAAI/bge-small-en-v1.5",
            kind="huggingface",
            source="BAAI/bge-small-en-v1.5",
            max_tokens=512,
            special_tokens=2,
            note="The baseline embedder. BERT WordPiece vocabulary of 30,522 tokens.",
        ),
        TokenizerSpec(
            id="minilm",
            label="all-MiniLM-L6-v2 · WordPiece · 256",
            model="sentence-transformers/all-MiniLM-L6-v2",
            kind="huggingface",
            source="sentence-transformers/all-MiniLM-L6-v2",
            max_tokens=256,
            special_tokens=2,
            note=(
                "sentence-transformers stops at 256 tokens, and the bundled tokenizer file "
                "truncates at 128. Both cuts are silent."
            ),
        ),
        TokenizerSpec(
            id="e5-multilingual",
            label="multilingual-e5-small · SentencePiece · 512",
            model="intfloat/multilingual-e5-small",
            kind="huggingface",
            source="intfloat/multilingual-e5-small",
            max_tokens=512,
            special_tokens=2,
            note="XLM-RoBERTa vocabulary (250k tokens) covering about 100 languages.",
        ),
        TokenizerSpec(
            id="nomic",
            label="nomic-embed-text v1.5 · WordPiece · 8192",
            model="nomic-ai/nomic-embed-text-v1.5",
            kind="huggingface",
            source="nomic-ai/nomic-embed-text-v1.5",
            max_tokens=8192,
            special_tokens=2,
            note="Long-context BERT variant with rotary embeddings.",
        ),
        TokenizerSpec(
            id="cl100k",
            label="OpenAI text-embedding-3 · cl100k BPE · 8191",
            model="text-embedding-3-small",
            kind="tiktoken",
            source="cl100k_base",
            max_tokens=8191,
            note="Byte-level BPE. Cloud APIs usually reject over-long input instead of truncating.",
        ),
        TokenizerSpec(
            id="gemini",
            label="Gemini embedding · approx. · 2048",
            model="gemini-embedding-001",
            kind="approx",
            max_tokens=2048,
            note="No public tokenizer; counted as about four characters per token.",
        ),
    ]
}

#: For Params models: a tokenizer choice, with readable labels for the settings form.
TokenizerId = Literal["bge-small", "minilm", "e5-multilingual", "nomic", "cl100k", "gemini"]
DEFAULT_TOKENIZER: TokenizerId = "bge-small"
TOKENIZER_LABELS: dict[str, Any] = {k: v.label for k, v in TOKENIZERS.items()}
assert set(TokenizerId.__args__) == set(TOKENIZERS)  # type: ignore[attr-defined]


class UnknownTokenizerError(KeyError):
    def __str__(self) -> str:
        return f"Unknown tokenizer '{self.args[0]}'"


class TokenCount(BaseModel):
    tokens: int
    #: Character offset where the model stops reading, if the text is over the limit.
    cut_at: int | None = None


class TokenCounter:
    """Counts tokens for one tokenizer, with the character offset where truncation cuts."""

    def __init__(self, spec: TokenizerSpec) -> None:
        self.spec = spec
        self._impl: Any = None
        self.approximate = spec.kind == "approx"
        self.error = ""
        if spec.kind == "huggingface":
            self._impl = _hf_tokenizer(spec.source)
        elif spec.kind == "tiktoken":
            self._impl = _tiktoken(spec.source)
        if spec.kind != "approx" and self._impl is None:
            self.approximate = True
            self.error = f"Could not load the {spec.model} tokenizer; counts are approximate"

    @property
    def budget(self) -> int:
        """Tokens available for the text itself, after the model's special tokens."""
        return self.spec.max_tokens - self.spec.special_tokens

    def count(self, text: str) -> int:
        return self.count_many([text])[0].tokens

    def count_many(self, texts: Sequence[str]) -> list[TokenCount]:
        if not texts:
            return []
        budget = self.budget
        if self._impl is None:
            return [
                TokenCount(
                    tokens=approx_tokens(t) + self.spec.special_tokens,
                    cut_at=budget * 4 if approx_tokens(t) > budget else None,
                )
                for t in texts
            ]
        if self.spec.kind == "tiktoken":
            results = []
            for text in texts:
                ids = self._impl.encode(text, disallowed_special=())
                cut = len(self._impl.decode(ids[:budget])) if len(ids) > budget else None
                results.append(TokenCount(tokens=len(ids), cut_at=cut))
            return results
        encodings = self._impl.encode_batch(list(texts), add_special_tokens=False)
        results = []
        for enc in encodings:
            n = len(enc.ids)
            cut = enc.offsets[budget - 1][1] if n > budget else None
            results.append(TokenCount(tokens=n + self.spec.special_tokens, cut_at=cut))
        return results

    def split_points(self, text: str, size: int, overlap: int) -> list[tuple[int, int]]:
        """Character spans of consecutive windows of ``size`` tokens, ``overlap`` repeated."""
        if self._impl is None or self.spec.kind == "tiktoken":
            offsets = _approx_offsets(text) if self._impl is None else self._tiktoken_offsets(text)
        else:
            offsets = list(self._impl.encode(text, add_special_tokens=False).offsets)
        if not offsets:
            return []
        step = max(1, size - overlap)
        spans = []
        for first in range(0, len(offsets), step):
            last = min(first + size, len(offsets)) - 1
            spans.append((offsets[first][0], offsets[last][1]))
            if last == len(offsets) - 1:
                break
        return spans

    def _tiktoken_offsets(self, text: str) -> list[tuple[int, int]]:
        ids = self._impl.encode(text, disallowed_special=())
        offsets, position = [], 0
        for token in ids:
            piece = self._impl.decode([token])
            offsets.append((position, position + len(piece)))
            position += len(piece)
        return offsets


def _approx_offsets(text: str) -> list[tuple[int, int]]:
    return [(i, min(i + 4, len(text))) for i in range(0, len(text), 4)]


_lock = threading.Lock()


@cache
def _hf_tokenizer(repo: str) -> Any:
    with _lock:
        try:
            from tokenizers import Tokenizer

            tokenizer = Tokenizer.from_pretrained(repo)
        except Exception:  # network, missing file or a bad cache: fall back to approximate
            return None
        tokenizer.no_truncation()
        tokenizer.no_padding()
        return tokenizer


@cache
def _tiktoken(encoding: str) -> Any:
    try:
        import tiktoken

        return tiktoken.get_encoding(encoding)
    except Exception:
        return None


@cache
def get_counter(tokenizer_id: str) -> TokenCounter:
    spec = TOKENIZERS.get(tokenizer_id)
    if spec is None:
        raise UnknownTokenizerError(tokenizer_id)
    return TokenCounter(spec)


def length_function(
    unit: Literal["characters", "tokens"], tokenizer_id: str
) -> Callable[[str], int]:
    """``len`` for characters, or the tokenizer's count (without special tokens)."""
    if unit == "characters":
        return len
    counter = get_counter(tokenizer_id)
    special = counter.spec.special_tokens
    return lambda text: max(0, counter.count(text) - special) if text else 0
