"""Retrieval primitives written out by hand: BM25, cosine top-k, RRF fusion."""

from __future__ import annotations

import math
from collections import Counter

import numpy as np


class BM25:
    """Okapi BM25.

    score(q, d) = sum over terms t in q of
        idf(t) * tf(t,d) * (k1 + 1) / (tf(t,d) + k1 * (1 - b + b * |d| / avgdl))

    idf(t) = ln(1 + (N - df + 0.5) / (df + 0.5))   (Lucene variant, always >= 0)

    k1 controls term-frequency saturation (the 10th "fintech" adds little);
    b controls length normalization (long chunks don't win just by size).
    """

    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tfs = [Counter(doc) for doc in docs]
        self.lengths = np.array([len(doc) for doc in docs], dtype=np.float64)
        self.avgdl = float(self.lengths.mean()) if len(docs) else 0.0
        n = len(docs)
        df = Counter(term for doc in docs for term in set(doc))
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        out = np.zeros(len(self.tfs))
        norm = self.k1 * (1 - self.b + self.b * self.lengths / self.avgdl)
        for term in set(query):
            idf = self.idf.get(term)
            if idf is None:
                continue
            tf = np.array([doc_tf.get(term, 0) for doc_tf in self.tfs], dtype=np.float64)
            out += idf * tf * (self.k1 + 1) / (tf + norm)
        return out


def top_k(scores: np.ndarray, k: int) -> list[tuple[int, float]]:
    """Indices of the k highest scores, sorted descending.

    argpartition is O(n) to find the top k, then we only sort those k.
    """
    k = min(k, len(scores))
    if k <= 0:
        return []
    idx = np.argpartition(-scores, k - 1)[:k]
    idx = idx[np.argsort(-scores[idx], kind="stable")]
    return [(int(i), float(scores[i])) for i in idx]


def cosine_scores(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Cosine similarity of one query against every row.

    cos(a, b) = a·b / (|a||b|). Vectors are L2-normalized at embed time,
    so this is just a matrix-vector dot product.
    """
    return matrix @ query_vec


class FaissIndex:
    """Same search as cosine_scores + top_k, via FAISS IndexFlatIP.

    Flat = exact brute force (fine for a few thousand chunks). At millions of
    vectors you would switch to an approximate index (IVF, HNSW).
    """

    def __init__(self, matrix: np.ndarray):
        import faiss

        self.index = faiss.IndexFlatIP(matrix.shape[1])
        self.index.add(np.ascontiguousarray(matrix, dtype=np.float32))

    def search(self, query_vec: np.ndarray, k: int) -> list[tuple[int, float]]:
        scores, ids = self.index.search(query_vec.reshape(1, -1).astype(np.float32), k)
        return [(int(i), float(s)) for i, s in zip(ids[0], scores[0], strict=True) if i != -1]


def rrf_fuse(rankings: list[list[int]], k: int = 60) -> list[tuple[int, float]]:
    """Reciprocal Rank Fusion: score(d) = sum over rankings of 1 / (k + rank(d)).

    Uses ranks only, so BM25 scores (unbounded) and cosine scores ([-1, 1])
    never need to be put on the same scale. k=60 is the value from the
    original paper (Cormack et al., 2009); it dampens the top-1 advantage.
    """
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, start=1):
            fused[doc] = fused.get(doc, 0.0) + 1.0 / (k + rank)
    return sorted(fused.items(), key=lambda item: (-item[1], item[0]))
