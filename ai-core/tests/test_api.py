"""API contract tests with a BM25-only retriever (no model download).

TestClient is used WITHOUT a `with` block, so the lifespan (which loads the
models) does not run; we inject a small retriever instead.
"""

import pytest
from fastapi.testclient import TestClient

from startuplens_rag.api import app
from startuplens_rag.chunking import Chunk
from startuplens_rag.pipeline import Retriever

CHUNKS = [
    Chunk("1", "en:Churn", "Churn rate", "https://c", "", "Churn rate measures customers lost."),
    Chunk("2", "vi:NH", "Ngân hàng", "https://n", "", "Ngân hàng Nhà nước phát hành tiền."),
]


@pytest.fixture
def client():
    app.state.retriever = Retriever(CHUNKS, embedder=None, reranker=None)
    yield TestClient(app)
    del app.state.retriever


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "chunks": 2}


def test_bm25_search_returns_citations(client):
    body = client.post("/search", json={"query": "churn customers", "mode": "bm25"}).json()
    assert body["found"] is True
    assert body["results"][0]["title"] == "Churn rate"
    assert body["results"][0]["url"] == "https://c"
    assert "total" in body["timings_ms"]


def test_unaccented_vietnamese_query_matches(client):
    body = client.post("/search", json={"query": "ngan hang phat hanh", "mode": "bm25"}).json()
    assert body["results"][0]["title"] == "Ngân hàng"


@pytest.mark.parametrize(
    "payload",
    [{"query": ""}, {"query": "x" * 501}, {"query": "ok?", "k": 0}, {"query": "ok", "mode": "x"}],
)
def test_rejects_invalid_requests(client, payload):
    assert client.post("/search", json=payload).status_code == 422


def test_rerank_mode_rejected_when_disabled(client):
    response = client.post("/search", json={"query": "churn", "mode": "hybrid_rerank"})
    assert response.status_code == 400
