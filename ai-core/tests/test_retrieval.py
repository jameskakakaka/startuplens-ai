import math

import numpy as np
import pytest

from startuplens_rag.retrieval import BM25, FaissIndex, cosine_scores, rrf_fuse, top_k


def test_bm25_matches_hand_computation():
    docs = [["cat", "cat", "dog"], ["dog"], ["fish"]]
    bm25 = BM25(docs, k1=1.5, b=0.75)
    # df(cat)=1, N=3 -> idf = ln(1 + 2.5/1.5)
    idf = math.log(1 + (3 - 1 + 0.5) / (1 + 0.5))
    avgdl = 5 / 3
    norm = 1.5 * (1 - 0.75 + 0.75 * 3 / avgdl)
    expected = idf * 2 * 2.5 / (2 + norm)
    scores = bm25.scores(["cat"])
    assert scores[0] == pytest.approx(expected)
    assert scores[1] == scores[2] == 0


def test_bm25_prefers_rare_terms():
    docs = [["fintech", "the"], ["the"], ["the"]]
    bm25 = BM25(docs)
    assert bm25.idf["fintech"] > bm25.idf["the"]


def test_top_k_sorted_and_bounded():
    scores = np.array([0.1, 0.9, 0.5, 0.7])
    assert [i for i, _ in top_k(scores, 2)] == [1, 3]
    assert len(top_k(scores, 10)) == 4
    assert top_k(scores, 0) == []


def test_faiss_flat_ip_equals_numpy_cosine():
    rng = np.random.default_rng(0)
    matrix = rng.normal(size=(50, 16)).astype(np.float32)
    matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
    query = matrix[7] + 0.1
    query /= np.linalg.norm(query)
    numpy_hits = top_k(cosine_scores(query, matrix), 5)
    faiss_hits = FaissIndex(matrix).search(query, 5)
    assert [i for i, _ in numpy_hits] == [i for i, _ in faiss_hits]
    assert numpy_hits[0][0] == 7


def test_rrf_rewards_agreement_between_rankers():
    fused = rrf_fuse([[1, 2, 3], [3, 1, 4]], k=60)
    order = [doc for doc, _ in fused]
    assert order[0] == 1  # rank 1 + rank 2 beats rank 3 + rank 1
    assert set(order) == {1, 2, 3, 4}
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)
