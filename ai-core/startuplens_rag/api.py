"""FastAPI service: POST /search, GET /health.

Run: uvicorn startuplens_rag.api:app --port 8000
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool

from .chunking import chunk_corpus
from .embeddings import E5Embedder
from .grounding import is_answerable
from .ingest import load_corpus
from .pipeline import Mode, Retriever
from .rerank import CrossEncoderReranker
from .text import normalize

ROOT = Path(__file__).resolve().parent.parent
SEARCH_TIMEOUT_S = float(os.getenv("SEARCH_TIMEOUT_S", "10"))
CHUNKING = os.getenv("CHUNKING", "section")
ENABLE_RERANK = os.getenv("ENABLE_RERANK", "1") == "1"
# Top-1 re-ranker score below which we answer "not found".
# Value from results/ablation.json (see README, "Abstention").
ABSTAIN_THRESHOLD = float(os.getenv("ABSTAIN_THRESHOLD", "-0.47"))

log = logging.getLogger("startuplens_rag")
logging.basicConfig(level=logging.INFO, format="%(message)s")


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    k: int = Field(default=5, ge=1, le=20)
    mode: Mode = "hybrid_rerank"

    @field_validator("query")
    @classmethod
    def clean(cls, value: str) -> str:
        value = normalize(value)
        if len(value) < 2:
            raise ValueError("query is empty after normalization")
        return value


class Citation(BaseModel):
    rank: int
    title: str
    section: str
    url: str
    text: str
    score: float


class SearchResponse(BaseModel):
    request_id: str
    found: bool
    results: list[Citation]
    timings_ms: dict[str, float]


@asynccontextmanager
async def lifespan(app: FastAPI):
    start = time.perf_counter()
    chunks = chunk_corpus(load_corpus(ROOT / "data" / "corpus"), CHUNKING)
    reranker = CrossEncoderReranker() if ENABLE_RERANK else None
    embedder = E5Embedder(cache_dir=ROOT / "artifacts")
    app.state.retriever = Retriever(chunks, embedder=embedder, reranker=reranker)

    # Warm up BEFORE accepting traffic. Passage vectors may come from the disk
    # cache, in which case the model was never loaded; without this, the first
    # request paid ~6 s of model loading and could hit the 10 s timeout.
    embedder.embed_query("warm up")
    embedder.embed_query.cache_clear()
    if reranker:
        # A full-size batch: a tiny one does not trigger the allocations and
        # kernel selection that the first real 20-pair batch would (~10 s).
        sample = [c.embed_text for c in chunks[: app.state.retriever.candidates]]
        reranker.scores("warm up the re-ranker", sample)
    log.info('{"event": "startup", "chunks": %d, "ms": %.0f}', len(chunks),
             (time.perf_counter() - start) * 1000)
    yield


app = FastAPI(title="StartupLens RAG", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health(request: Request) -> dict:
    retriever = getattr(request.app.state, "retriever", None)
    return {"status": "ok" if retriever else "starting",
            "chunks": len(retriever.chunks) if retriever else 0}


@app.post("/search", response_model=SearchResponse)
async def search(body: SearchRequest, request: Request) -> SearchResponse:
    request_id = str(uuid.uuid4())
    retriever: Retriever = request.app.state.retriever
    if body.mode == "hybrid_rerank" and retriever.reranker is None:
        raise HTTPException(400, "re-ranking is disabled on this server")

    start = time.perf_counter()
    try:
        # Model inference is CPU-bound; run it off the event loop, with a deadline.
        result = await asyncio.wait_for(
            run_in_threadpool(retriever.search, body.query, body.mode, body.k),
            timeout=SEARCH_TIMEOUT_S,
        )
    except TimeoutError as error:
        log.info('{"event": "search.timeout", "request_id": "%s"}', request_id)
        raise HTTPException(504, "search timed out") from error

    total_ms = (time.perf_counter() - start) * 1000
    # The abstention threshold is calibrated on re-ranker scores only.
    found = is_answerable(result.hits, ABSTAIN_THRESHOLD) if body.mode == "hybrid_rerank" \
        else bool(result.hits)
    log.info('{"event": "search", "request_id": "%s", "mode": "%s", "ms": %.1f, "found": %s}',
             request_id, body.mode, total_ms, str(found).lower())

    return SearchResponse(
        request_id=request_id,
        found=found,
        results=[
            Citation(rank=i, title=h.chunk.title, section=h.chunk.section, url=h.chunk.url,
                     text=h.chunk.text, score=h.score)
            for i, h in enumerate(result.hits if found else [], start=1)
        ],
        timings_ms={**result.timings_ms, "total": total_ms},
    )
