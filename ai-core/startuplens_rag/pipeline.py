"""End-to-end retriever: BM25, dense, hybrid (RRF) and hybrid + re-rank."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from .chunking import Chunk
from .embeddings import E5Embedder
from .rerank import CrossEncoderReranker
from .retrieval import BM25, cosine_scores, rrf_fuse, top_k
from .text import tokenize

Mode = Literal["bm25", "dense", "hybrid", "hybrid_rerank"]
MODES: tuple[Mode, ...] = ("bm25", "dense", "hybrid", "hybrid_rerank")


@dataclass
class Hit:
    chunk: Chunk
    score: float


@dataclass
class SearchResult:
    hits: list[Hit]
    timings_ms: dict[str, float] = field(default_factory=dict)


class Retriever:
    def __init__(
        self,
        chunks: list[Chunk],
        embedder: E5Embedder | None = None,
        reranker: CrossEncoderReranker | None = None,
        fold_diacritics: bool = True,
        candidates: int = 20,
    ):
        self.chunks = chunks
        self.embedder = embedder
        self.reranker = reranker
        self.fold = fold_diacritics
        self.candidates = candidates
        # BM25 sees the same header text as the embedder, for a fair comparison.
        self.bm25 = BM25([tokenize(c.embed_text, fold_diacritics) for c in chunks])
        self.matrix: np.ndarray | None = None
        if embedder is not None:
            self.matrix = embedder.embed_passages([c.embed_text for c in chunks])

    def _bm25_ranking(self, query: str, n: int) -> list[tuple[int, float]]:
        return top_k(self.bm25.scores(tokenize(query, self.fold)), n)

    def _dense_ranking(self, query: str, n: int) -> list[tuple[int, float]]:
        if self.embedder is None or self.matrix is None:
            raise RuntimeError("dense retrieval needs an embedder")
        return top_k(cosine_scores(self.embedder.embed_query(query), self.matrix), n)

    def search(self, query: str, mode: Mode = "hybrid", k: int = 5) -> SearchResult:
        timings: dict[str, float] = {}

        def timed(name, fn, *args):
            start = time.perf_counter()
            out = fn(*args)
            timings[name] = (time.perf_counter() - start) * 1000
            return out

        if mode == "bm25":
            ranked = timed("bm25", self._bm25_ranking, query, k)
        elif mode == "dense":
            ranked = timed("dense", self._dense_ranking, query, k)
        else:
            n = self.candidates
            sparse = timed("bm25", self._bm25_ranking, query, n)
            dense = timed("dense", self._dense_ranking, query, n)
            fused = timed(
                "fuse", rrf_fuse, [[i for i, _ in sparse], [i for i, _ in dense]]
            )
            if mode == "hybrid":
                ranked = fused[:k]
            elif mode == "hybrid_rerank":
                if self.reranker is None:
                    raise RuntimeError("hybrid_rerank needs a reranker")
                pool = [i for i, _ in fused[:n]]
                scores = timed(
                    "rerank",
                    self.reranker.scores,
                    query,
                    [self.chunks[i].embed_text for i in pool],
                )
                ranked = sorted(zip(pool, scores, strict=True), key=lambda x: -x[1])[:k]
            else:
                raise ValueError(f"unknown mode {mode!r}")

        hits = [Hit(self.chunks[i], s) for i, s in ranked]
        return SearchResult(hits, timings)
