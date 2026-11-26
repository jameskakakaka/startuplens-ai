# StartupLens AI

**Turn a startup pitch into a structured, evidence-graded screening report, and
retrieve grounded, cited evidence for it from a bilingual (Vietnamese / English)
knowledge base.**

Early-stage screening means reading many unstructured pitches. LLMs can
summarise them, but raw output drifts in format, sounds confident on thin
evidence, and can be steered by instructions hidden in the pitch. This project
is about the engineering around the model: contracts, retrieval, and
measurement.

| Part | Stack | What it does |
|---|---|---|
| **Web app** (`src/`) | Next.js 16, TypeScript, OpenAI Structured Outputs, Zod, Prisma + PostgreSQL | Pitch → 3 scored dimensions with rationales, risks, information gaps, founder questions, calibrated confidence. History, compare, delete. |
| **Retrieval service** (`ai-core/`) | Python, Hugging Face (multilingual-e5-small, mMiniLM cross-encoder), FAISS, FastAPI | Hybrid BM25 + dense retrieval with re-ranking and an abstention gate over 21 Wikipedia articles; 47-question gold set; ablation and latency benchmarks. |

---

## Architecture

```mermaid
flowchart LR
  subgraph Retrieval service - ai-core
    A[Wikipedia API<br/>21 articles, vi + en] --> B[Ingest<br/>NFC + strip boilerplate]
    B --> C{Chunk}
    C -->|fixed 200w / 40 overlap| D
    C -->|section-aware ≤200w| D[Chunks]
    D --> E1[BM25<br/>hand-written, diacritic-folded]
    D --> E2[e5 embeddings<br/>384-d, L2-normalized]
    E2 --> F[(Cosine / FAISS<br/>IndexFlatIP)]
    Q[Query] --> E1 & F
    E1 --> G[RRF fusion k=60]
    F --> G
    G --> H[Cross-encoder re-rank<br/>top 20]
    H --> I{top-1 score ≥ τ?}
    I -->|yes| J[Cited chunks]
    I -->|no| K[NOT_FOUND]
    J & K --> L[Eval: Recall@k, MRR,<br/>abstention, latency]
  end

  subgraph Web app - Next.js
    U[Pitch form] --> V[POST /api/analyze<br/>Zod in]
    V --> W[Prompt: rubric +<br/>escaped untrusted data]
    W --> X[OpenAI Structured Outputs]
    X --> Y[Strict Zod validation]
    Y --> Z[HMAC-signed report]
    Z --> S[POST /api/analyses<br/>verify signature] --> PG[(PostgreSQL)]
  end
```

The two parts are independent today: the retrieval service is not yet wired
into the analysis prompt (see *Future work*).

---

## Tech choices and why

| Choice | Why | Alternative considered |
|---|---|---|
| `intfloat/multilingual-e5-small` | Multilingual (vi + en in one space), 118M params, 384-d, runs on CPU, ~470 MB | `bge-m3` (stronger, 2.2 GB, slow on CPU); PhoBERT (Vietnamese only) |
| BM25 written by hand | The formula is short; owning it makes IDF / saturation / length-norm explainable | `rank_bm25`, Elasticsearch |
| Diacritic folding for BM25 | Users type Vietnamese without tone marks; measured gain below | Word segmentation (underthesea), not done |
| RRF for fusion | Uses ranks, so BM25 and cosine scores need no calibration | Weighted score sum (needs normalization and tuning) |
| `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` | Multilingual cross-encoder, small enough for CPU | `bge-reranker-v2-m3` (2.2 GB) |
| NumPy cosine + FAISS `IndexFlatIP` | ~400 chunks: exact search is instant; FAISS shown equal in a test | HNSW / IVF (needed at millions of vectors), Qdrant |
| FastAPI + Pydantic | Typed request/response schemas, async with threadpool for CPU-bound inference | Flask |
| OpenAI Structured Outputs + Zod (web) | Decode-time JSON schema, then a stricter runtime schema (ranges, lengths) | Free-text + regex parsing |

---

## Quickstart

Retrieval service (Python 3.12, CPU only, ~1.2 GB venv and ~950 MB of models on first run):

```bash
cd ai-core && uv venv --python 3.12
uv pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 && uv pip install -r requirements.txt
.venv/bin/pytest -q
.venv/bin/uvicorn startuplens_rag.api:app --port 8000
curl -s localhost:8000/search -H 'content-type: application/json' -d '{"query":"Tỷ lệ LTV/CAC bao nhiêu là tốt?"}'
```

Or with Docker: `docker build -t startuplens-rag ai-core && docker run -p 8000:8000 startuplens-rag`
(the Dockerfile is written but has not been built in this environment yet).

Web app (needs Node 22, Docker for Postgres, and an OpenAI key in `.env.local`, see `.env.example`):

```bash
npm ci && docker compose up -d && cp .env.example .env.local
npx prisma migrate deploy && npm run dev
```

Tests: `npm run test:run` (60 passed, 3 live tests skipped unless `RUN_LIVE_AI_TESTS=true`) and
`cd ai-core && .venv/bin/pytest -q` (30 passed). CI runs both plus typecheck and lint.

---

## Evaluation

### Gold set — `ai-core/data/eval/gold.jsonl`

47 questions written against the corpus, each with gold document(s) and exact
**evidence phrases** (checked to exist by `scripts/build_gold_set.py`).

| Type | n | Example |
|---|---|---|
| Vietnamese | 13 | *Ngân hàng Quốc gia Việt Nam được thành lập theo sắc lệnh nào?* |
| Vietnamese without diacritics | 2 | *ngan hang nha nuoc viet nam dai dien tai nhung to chuc quoc te nao* |
| English | 16 | *What LTV to CAC ratio is considered a very good level?* |
| Cross-lingual | 8 | *Gross churn và net churn khác nhau ở điểm nào?* → English article |
| No answer | 8 | *MoMo có bao nhiêu người dùng tại Việt Nam?* (the corpus mentions Momo, but not this) |

A chunk is **relevant** if it comes from a gold document and contains a gold
evidence phrase (accent- and case-insensitive). Labels therefore work for any
chunking. Both strategies keep 100% of questions labelable (no evidence phrase
is split by a chunk boundary).

### Ablation — 39 answerable questions

`cd ai-core && .venv/bin/python scripts/run_eval.py` (≈15 min on CPU, no API cost) →
`results/ablation.json`, `results/ablation.md`.

| Chunking | Retrieval | R@1 | R@3 | R@5 | R@10 | MRR@10 |
|---|---|---|---|---|---|---|
| fixed | BM25 | 0.64 | 0.79 | 0.85 | 0.85 | 0.726 |
| fixed | dense | 0.59 | 0.77 | 0.90 | 0.90 | 0.699 |
| fixed | hybrid (RRF) | 0.72 | 0.79 | 0.82 | 0.87 | 0.761 |
| fixed | hybrid + re-rank | 0.82 | 0.90 | 0.95 | 0.95 | 0.872 |
| section | BM25 | 0.72 | 0.85 | 0.87 | 0.87 | 0.784 |
| section | dense | 0.62 | 0.79 | 0.90 | 0.92 | 0.723 |
| section | hybrid (RRF) | 0.74 | 0.79 | 0.90 | 0.92 | 0.792 |
| **section** | **hybrid + re-rank** | **0.90** | **0.92** | **0.95** | **0.97** | **0.915** |

Recall@5 by question type (section chunking):

| Type (n) | BM25 | dense | hybrid | hybrid + re-rank |
|---|---|---|---|---|
| vi (13) | 1.00 | 1.00 | 1.00 | 1.00 |
| en (16) | 1.00 | 0.94 | 1.00 | 1.00 |
| cross-lingual (8) | 0.38 | 0.88 | 0.50 | 0.88 |
| vi without diacritics (2) | 1.00 | 0.00 | 1.00 | 0.50 |

**What the numbers say**
- **Re-ranking is the biggest single gain**: R@1 goes from 0.74 to 0.90 with section chunks.
- **Section-aware chunking beats fixed windows** for every retriever on MRR (e.g. BM25 0.726 → 0.784).
- **Naive hybrid can be worse than one of its parts.** For cross-lingual questions BM25 is
  near-useless (R@5 0.38), and equal-weight RRF lets it push dense's correct hits down
  (dense 0.88 → hybrid 0.50). The re-ranker recovers this (0.88).
- **Diacritic folding helps BM25 on unaccented queries** (BM25 MRR on those questions: 0.23 → 0.75
  without vs with folding). Dense fails them completely: `show_tokenization.py` shows that
  unaccented Vietnamese splits into different subwords, and its cosine to the accented
  query (0.807) is *lower* than to the English translation (0.828). n = 2, so this is an
  illustration, not a result.

### Abstention ("not found")

Rule: answer only if the top-1 score ≥ τ. τ is chosen by **leave-one-out** (each
question is scored with a τ fitted on the other 46).

| Signal (section chunking) | Mean top-1, answerable | Mean top-1, no-answer | LOO accuracy |
|---|---|---|---|
| Always answer (baseline) | – | – | 0.83 (39/47) |
| Dense cosine | 0.875 | 0.836 | 0.83 |
| Cross-encoder logit | 6.7 | –3.5 | **0.91** |

Cosine similarities from e5 are compressed into a narrow band, so they carry no
usable signal beyond the trivial baseline; the re-ranker's logit does. The API
uses τ = −0.47 (fitted on all 47 questions, so the LOO number is the honest
estimate). At that τ it wrongly answers 1 of 8 unanswerable questions (q46) and
refuses 3 answerable ones (q14, q15, q37) — the same three where retrieval
failed, so refusing is the better outcome there.

### Failure analysis (best configuration)

| Question | Rank of first relevant | Root cause | Fix tried |
|---|---|---|---|
| q37 *Rào cản chuyển đổi về tài chính gồm những gì?* | not in top 10 | Cross-lingual; "rào cản" matches a Vietnamese crowdfunding section ("Rủi ro và rào cản") lexically, and the English chunk never enters the hybrid top 20, so the re-ranker cannot rescue it | Re-ranking (no effect). Next: query translation, or weight dense higher than BM25 for cross-lingual queries |
| q14 unaccented *ngan hang nha nuoc … to chuc quoc te nao* | 9 | Re-ranker was trained on accented text and down-ranks the right chunk (BM25 had it at rank 1) | None yet. Next: restore diacritics before re-ranking, or skip the re-ranker when the query has no tone marks |
| q15 unaccented *bao nhieu phan tram … tai khoan ngan hang* | 4 | Same as q14 | Same |
| q31 *What exit events do venture capitalists hope for?* | 3 | Several VC chunks discuss exits; the one with the evidence phrase is not the most specific | Acceptable (R@3) |
| q46 *How much did Vietnamese fintech startups raise in 2024?* (no answer) | answered | Near miss: a "fintech … raised in 2024" chunk about **Africa** scores above τ | Abstention gate. Next: entity / country consistency check |
| q01, q02 (*kỳ lân*, *decacorn*) | — | **Label error**: the *Khởi nghiệp* article also contains the answer, but v1 labels only listed *Kỳ lân*. Found while reading failures | Labels corrected and re-run (v1 results are in the git history: section hybrid+rerank R@1 was 0.87) |

### Not evaluated (and why)
- **Answer faithfulness / relevance with LLM-as-a-judge, RAGAS, human review**: needs a paid
  generator and judge; no API calls were made. The prompt (`grounding.build_grounded_prompt`)
  and the citation-checking schema (`GroundedAnswer`) are implemented and unit-tested only.
- The web app's LLM behaviour is covered by 3 opt-in live smoke tests (evidence-rich, sparse,
  prompt-injection), run once each — not a statistical evaluation.

---

## Performance

Measured over HTTP with `scripts/bench_latency.py`: all 47 gold questions, top-5, a
fresh server per row, on a laptop CPU (Intel i5-1334U, 12 threads, 7.6 GB RAM, WSL2, no GPU).
**Cold** = each question seen for the first time; **warm** = same questions again, so the
query-embedding LRU cache (`E5Embedder.embed_query`) skips the e5 forward pass.
Raw output: `ai-core/results/latency.jsonl`.

| Mode | Concurrency | Cold p50 / p95 (ms) | Warm p50 / p95 (ms) | Cold → warm throughput (req/s) |
|---|---|---|---|---|
| BM25 | 1 | 6 / 10 | 6 / 7 | 108 → 179 |
| dense | 1 | 48 / 101 | 5 / 7 | 18 → 202 |
| hybrid | 1 | 68 / 123 | 7 / 10 | 13 → 134 |
| hybrid | 4 | 259 / 325 | 20 / 29 | 14 → 193 |
| hybrid + re-rank | 1 | 2,361 / 3,275 | 2,476 / 3,567 | 0.41 → 0.40 |
| hybrid + re-rank | 4 | 8,062 / 9,835 (**11 of 47 timed out**, 504) | 8,208 / 9,319 (**29 of 47 timed out**) | 0.35 → 0.16 |

**Reading the numbers**
- **Caching repeated queries cuts hybrid p50 from 68 ms to 7 ms.** Almost all of the cost is
  the query's e5 forward pass; BM25 and the 418×384 dot product take a few ms.
- **Concurrency does not buy throughput on CPU** (hybrid, cold: 13 → 14 req/s at 4×):
  PyTorch already uses all cores for one forward pass, so parallel requests just queue and
  p50 rises from 68 to 259 ms.
- **The re-ranker dominates**: 20 (query, chunk) pairs × up to 512 tokens through a 12-layer
  cross-encoder is ~2.4 s per query on this CPU (p50). It buys +16 points of Recall@1 for
  ~35× the latency of hybrid. The query cache does not help here, which is why warm ≈ cold.
- **At 4× concurrency the re-ranker breaks the 10 s deadline**, and it gets *worse* over time
  (11 → 29 timeouts from the first to the second pass): `asyncio.wait_for` returns 504 to the
  client, but the computation keeps running in the threadpool (Python threads cannot be
  cancelled), so abandoned work piles up. The server needs load shedding (a bounded queue
  that answers 503 immediately) before re-ranking can be the default under load.
- **Two cold-start bugs found by the benchmark, both fixed:** (1) the e5 model was never
  loaded at startup because passage vectors came from the disk cache, so the first request
  paid ~6 s and could time out; (2) warming the re-ranker with one tiny pair was not enough —
  the first real 20-pair batch still took ~10 s (504). The server now warms both models with
  a realistic batch; startup takes ~28 s and the first request returns in ~5.7 s. With the
  old warm-up, the re-rank cold p50 at 1× was 3,873 ms (the gap to warm was all warm-up).

Next steps, not done: fewer re-rank candidates (10 instead of 20) or `max_length=256`,
batching requests, ONNX Runtime / int8 quantization of the cross-encoder, a GPU, and vLLM
only once a self-hosted generator is added.

---

## Limitations
- **Small eval**: 39 answerable + 8 unanswerable questions; one question = 2.6 points of
  Recall. Differences under ~5 points are within noise.
- **Gold set written by the author**, who had read the corpus; questions may share wording
  with the text more than real users' questions would (this favours BM25).
- **Wikipedia is not a due-diligence source**; it stands in for a real document store
  (pitch decks, filings).
- **No word segmentation** for Vietnamese; syllable tokens only.
- **No generation in the loop**: retrieval quality is measured, answer quality is not.
- Web app: no authentication or rate limiting; the HMAC signature prevents forged saves,
  not abuse.

## Future work
1. Wire `/search` into `/api/analyze` so reports cite retrieved evidence.
2. Run generation + LLM-as-a-judge (faithfulness, answer relevance) with position-swap and a
   small human-agreement check; estimate cost first.
3. Fix the two failure clusters: cross-lingual (query translation, weighted RRF) and
   unaccented queries (diacritic restoration before re-ranking).
4. Fine-tune the embedder or re-ranker on in-domain (query, passage) pairs; Vietnamese
   intent classifier in PyTorch.
5. Serving: batch re-ranker inference, ONNX / int8 quantization; vLLM if a self-hosted
   generator is added.

See [`docs/fundamentals.md`](docs/fundamentals.md) for the concepts behind each step.

## License
Code: MIT. Corpus: Wikipedia articles under CC BY-SA 4.0 (revision ids and URLs in
`ai-core/data/corpus/*.json`).
