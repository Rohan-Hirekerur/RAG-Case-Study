"""The evidence matcher: does a piece of text contain a gold evidence quote?

It works the same whichever parser or chunker produced the text. Both sides are normalised
(case, punctuation, currency signs, footnote markers), then compared with a fuzzy partial match
so small differences in spacing or hyphenation don't matter. Text that keeps the words but loses
their order, such as a table read column by column, correctly fails to match.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from pydantic import BaseModel
from rapidfuzz import fuzz

DEFAULT_THRESHOLD = 90.0

_SUPERSCRIPTS = str.maketrans("", "", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_NON_WORD = re.compile(r"[^0-9a-z.%]+")
_LOOSE_DOT = re.compile(r"(?<!\d)\.|\.(?!\d)")  # keep decimal points, drop full stops
_SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    lowered = text.translate(_SUPERSCRIPTS).lower()
    cleaned = _LOOSE_DOT.sub(" ", _NON_WORD.sub(" ", lowered))
    return _SPACES.sub(" ", cleaned).strip()


#: Normalised quotes shorter than this must match exactly. Fuzzy matching is unsafe for them:
#: "q3 331.2" scores 93 against ".3 331.2" (the end of "338.3 331.2"), a different number.
SHORT_EVIDENCE_CHARS = 24


def match_score(evidence: str, text: str) -> float:
    """0 to 100: how well the best-matching part of ``text`` matches ``evidence``.

    Short quotes only reach the threshold on an exact match; their fuzzy score is still
    reported, capped just below it, so near misses stay visible.
    """
    needle, haystack = normalize(evidence), normalize(text)
    if not needle or not haystack:
        return 0.0
    if needle in haystack:
        return 100.0
    score = float(fuzz.partial_ratio(needle, haystack))
    if len(needle) < SHORT_EVIDENCE_CHARS:
        return min(score, DEFAULT_THRESHOLD - 1)
    return score


def contains_evidence(text: str, evidence: str, threshold: float = DEFAULT_THRESHOLD) -> bool:
    return match_score(evidence, text) >= threshold


class EvidenceMatch(BaseModel):
    evidence: str
    found: bool
    score: float


def match_all(
    text: str, evidence: Sequence[str], threshold: float = DEFAULT_THRESHOLD
) -> list[EvidenceMatch]:
    matches = []
    for quote in evidence:
        score = match_score(quote, text)
        matches.append(EvidenceMatch(evidence=quote, found=score >= threshold, score=score))
    return matches


def is_relevant(text: str, evidence: Sequence[str], threshold: float = DEFAULT_THRESHOLD) -> bool:
    """A chunk is relevant if it contains at least one evidence quote."""
    return any(contains_evidence(text, quote, threshold) for quote in evidence)


def fact_in_text(fact: str, text: str) -> bool:
    """Key facts are short ("18.4%", "XF-RO-75"), so they must appear as whole tokens."""
    needle, haystack = normalize(fact), normalize(text)
    if not needle:
        return False
    return re.search(rf"(?<![0-9a-z.]){re.escape(needle)}(?![0-9a-z%])", haystack) is not None
