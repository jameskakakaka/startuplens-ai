"""Retrieval metrics and relevance labels.

Relevance is defined by EVIDENCE TEXT, not by chunk id: a chunk is relevant
to a question if it comes from one of the gold documents AND contains one of
the gold evidence phrases. This makes one gold set reusable across chunking
strategies (chunk ids change when chunking changes; the text does not).
"""

from __future__ import annotations

from .chunking import Chunk
from .text import strip_diacritics


def _match_form(text: str) -> str:
    return " ".join(strip_diacritics(text).lower().split())


def is_relevant(chunk: Chunk, doc_ids: list[str], evidence: list[str]) -> bool:
    if chunk.doc_id not in doc_ids:
        return False
    haystack = _match_form(chunk.text)
    return any(_match_form(phrase) in haystack for phrase in evidence)


def recall_at_k(relevant_flags: list[bool], k: int) -> float:
    """1.0 if any relevant chunk is in the top k, else 0.0 (a.k.a. hit rate).

    Each question has one answer that may live in a few chunks, so "did we
    retrieve at least one supporting chunk" is the quantity that matters for
    the generator.
    """
    return 1.0 if any(relevant_flags[:k]) else 0.0


def reciprocal_rank(relevant_flags: list[bool]) -> float:
    """1 / rank of the first relevant chunk (0 if none). Mean over questions = MRR."""
    for rank, flag in enumerate(relevant_flags, start=1):
        if flag:
            return 1.0 / rank
    return 0.0


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0
