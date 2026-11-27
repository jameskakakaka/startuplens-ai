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
| **Generation + evaluation** (`ai-core/`) | Qwen2.5-0.5B / 1.5B-Instruct, mDeBERTa-xnli | Local answer generation with citations, schema-validated; NLI faithfulness and LLM-as-a-judge code (not yet run, see below). |
| **Fine-tuning** (`ai-core/`) | PyTorch, `peft` (LoRA), BANKING77 | Hand-written training loop; frozen vs LoRA vs full fine-tune for banking intent detection; zero-shot test on Vietnamese. |
| **OCR → extraction** (`ai-core/`) | EasyOCR, Pydantic | Vietnamese receipts → merchant / date / total with schema validation; CER and field accuracy, clean vs noisy. |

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
| Qwen2.5-0.5B generator, Qwen2.5-1.5B judge (local) | Free and offline; the judge is a different, larger model to avoid self-preference | A hosted LLM (stronger, costs money; not used) |
| mDeBERTa-xnli for faithfulness | Sentence-level entailment is cheap, deterministic and multilingual | RAGAS with an LLM (needs a paid or larger model) |
| Hand-written PyTorch loop + `peft` LoRA | Every step (forward, loss, backward, step, model selection) is visible | Hugging Face `Trainer` |
| EasyOCR + rules + Pydantic | Pip-installable, supports Vietnamese, CPU; fields have checkable formats | Tesseract (needs system packages), a VLM (too large for CPU) |

---

## Quickstart

Retrieval service (Python 3.12, CPU only, ~1.2 GB venv and ~950 MB of models on first run):

```bash
cd ai-core && uv venv --python 3.12
uv pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.1 torchvision==0.29.1 && uv pip install -r requirements.txt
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
`cd ai-core && .venv/bin/pytest -q` (47 passed). CI runs both plus typecheck and lint.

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
`results/ablation.json`, `results/ablation.md`. These numbers were produced with torch 2.15.0;
the environment was later pinned to 2.14.1 (for EasyOCR) and the ablation has not been re-run
on it.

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

### Answer generation — what a 0.5B model does with good retrieval

`.venv/bin/python scripts/run_answer_eval.py retrieve generate report` →
`results/answers.jsonl`, `results/answer_eval.json`. Pipeline: best retriever → top-3
chunks → abstention gate (τ = −0.47) → Qwen2.5-0.5B-Instruct (greedy, CPU) prompted to cite
`[n]` or reply `NOT_FOUND` → parsed into the `GroundedAnswer` schema, which rejects a
non-refusal without a valid citation.

| Measure | Result |
|---|---|
| Unanswerable questions refused | **8 / 8** (7 by the gate, 1 by the generator) |
| Answerable questions answered | **19 / 39** — 3 refused by the gate, **17 refused by the generator** |
| … of those 17 generator refusals, evidence was in the context | **17 / 17** |
| Retrieved context contained the evidence (answerable) | 0.92 |
| Substantive answers with a valid citation | **1 / 19** |
| Generation speed (CPU, fp32) | 3.3 tokens/s incl. prompt prefill; 7.2 s per answer |

**What this shows**
- **Retrieval is no longer the bottleneck; the generator is.** The evidence was in the
  context for every question the model refused. A 0.5B model **over-refuses** when told to
  say `NOT_FOUND` if unsure.
- **Small models do not follow formatting instructions reliably.** 18 of 19 substantive
  answers dropped the `[n]` citations, so the schema rejected them — and the *only* answer
  that passed was `"The answer is [1]."`, which says nothing. **A valid format is not a good
  answer**: the validator is necessary, not sufficient. Fixes: constrained decoding /
  structured output, or a larger model.
- **Faithful is not correct.** q38 *Who is the governor of the State Bank of Vietnam?* →
  "Phạm Thanh Hà" (a *deputy* governor named in the same chunk). Every word is in the
  context, so a faithfulness metric would pass it; only a correctness check catches it.
  Several other answers were right but uncited (e.g. "3:1", "Marc Andreessen"); these are
  qualitative observations from reading `answers.jsonl`, not a scored metric.

### Not evaluated yet (code exists, not run)
- **NLI faithfulness** (`faithfulness.py`, RAGAS-style: share of answer sentences entailed by
  a retrieved chunk, mDeBERTa-xnli) and **LLM-as-a-judge** (`generation.py`: Qwen2.5-1.5B
  scores faithfulness and correctness 1–5 into a Pydantic-validated verdict). Both are
  unit-tested for parsing but were stopped before producing results (CPU time).
  Run: `scripts/run_answer_eval.py nli judge report`.
- **Human review** and judge-vs-human agreement: not done.
- The web app's LLM behaviour is covered by 3 opt-in live smoke tests (evidence-rich, sparse,
  prompt-injection), run once each — not a statistical evaluation.

---

## Fine-tuning: banking intent detection

`.venv/bin/python scripts/finetune_intent.py` → `results/intent.json` (≈1.5 h on CPU).

- **Data**: BANKING77 (77 intents, English). Train 10,003 → 9,002 train / 1,001 validation
  (stratified, seed 42); the official 3,080-example test split is used once, for the
  checkpoint with the best **validation** macro-F1.
- **Vietnamese**: `data/intent/vi_test.jsonl`, 80 utterances for 16 of the 77 intents, never
  used in training → **zero-shot cross-lingual** transfer. Written for this project by the AI
  assistant that helped build it; pending review by the author.
- **Model**: `multilingual-e5-small` + mean pooling + linear head; 3 epochs, batch 32, AdamW,
  linear warm-up/decay; LoRA r = 8 on attention query/value (lr 5e-4), full fine-tune with the
  word-embedding matrix frozen (lr 5e-5).

| Method | Trainable params | Train time (CPU) | Test acc | Test macro-F1 | Vietnamese zero-shot acc / macro-F1 |
|---|---|---|---|---|---|
| **Frozen e5 + logistic regression** | 29.6 K | **2 min** | **0.906** | **0.905** | **0.675** / 0.696 |
| Full fine-tune | 21.7 M (18.4%) | 37 min | 0.820 | 0.803 | 0.625 / 0.685 |
| LoRA r = 8 | 177 K (0.15%) | 55 min | 0.716 | 0.685 | 0.625 / 0.697 |

**What I learned**
- **Start with the simple baseline.** Frozen embeddings + a convex classifier converge in
  minutes and beat both fine-tunes at this budget.
- **Both fine-tunes were under-trained, not saturated**: validation accuracy was still rising
  (LoRA 0.57 → 0.72 → 0.73; full 0.71 → 0.81 → 0.85) when the linear schedule reached zero.
  Next: more epochs, a higher learning rate for the randomly initialised head, LoRA r = 16.
- **LoRA saves memory and storage, not compute.** It was not faster here: epochs took 27, 15
  and 12 min with LoRA vs 13, 11 and 12 min for full fine-tuning, because the backward pass
  still runs through all 12 layers (plus the low-rank matmuls). Its wins are optimizer state
  for ~0.15% of the parameters and a megabyte-sized adapter instead of a full model copy.
- **Cross-lingual transfer comes from the multilingual embedding space.** ~0.63–0.68
  accuracy on Vietnamese with zero Vietnamese training data; English fine-tuning did not
  improve it.

---

## OCR → information extraction (Vietnamese receipts)

`.venv/bin/python scripts/make_receipts.py && .venv/bin/python scripts/run_ocr_eval.py` →
`results/ocr_eval.json` (v1, before fixes: `results/ocr_eval_v1.json`).

- **Data**: 40 **synthetic** Vietnamese receipts (20 layouts × clean / noisy; noisy = rotation
  ±3°, Gaussian blur, speckle noise, JPEG quality 35), rendered with exact ground truth. They
  test the pipeline and its robustness to scan noise, not accuracy on real receipts.
- **Pipeline** (`startuplens_rag/receipts.py`): EasyOCR (vi + en, CPU) → boxes grouped into
  lines by vertical position → rules for merchant (first line), date (dd/mm/yyyy, validated),
  total (amount after "TỔNG CỘNG", accent-insensitive) → `Receipt` Pydantic schema.
- **CER** uses a hand-written Levenshtein distance.

| Metric | Clean v1 | **Clean** | Noisy v1 | **Noisy** |
|---|---|---|---|---|
| Total amount correct | 0% | **100%** | 20% | **100%** |
| Date correct | 100% | 100% | 100% | 100% |
| Merchant correct (ignoring diacritics) | 100% | 100% | 95% | 95% |
| Merchant correct (exact, with diacritics) | 45% | 45% | 0% | 0% |
| All three fields correct | 0% | **100%** | 20% | **95%** |
| CER | 0.32 | 0.03 | 0.43 | 0.19 |
| Seconds per image (CPU) | 9.9 | | 9.6 | |

**Failure analysis**
- **Letter O read as digit 0**: EasyOCR read `229.000đ` as `229.OOOđ` in the bold total line,
  so v1 extracted **no** totals from clean receipts. Fix: replace O/o with 0 only when it
  touches a digit or thousands separator (`fix_digit_confusions`); words like "CỘNG" are
  untouched. Rescored from the saved OCR lines, so the improvement is extraction only.
- **CER v1 → now is a metric change, not better OCR**: the reference no longer includes the
  `-----` separator rules, which carry no information but were ~¼ of the characters.
- **Vietnamese diacritics are the open problem**: "CỬA" → "CỦA", "XƯA" → "XUA". Exact
  merchant match is 45% clean and 0% noisy. Next: a Vietnamese-specific recogniser (e.g.
  VietOCR), or a dictionary / language-model correction step.
- **A VLM was not tried**: the smallest useful ones (~2B parameters, ~4 GB) are too slow on
  this CPU. Rules work here because the fields have checkable formats; a VLM would matter for
  free-form documents.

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
- **Generation is only partly evaluated**: abstention, citation validity and examples are
  measured; NLI faithfulness, LLM-judge scores and human review are not (see above). The
  generator is a 0.5B model, far smaller than a production one.
- **Synthetic OCR data** and an **AI-written Vietnamese intent test set** (pending author
  review): useful for mechanics and relative comparisons, not real-world accuracy.
- Web app: no authentication or rate limiting; the HMAC signature prevents forged saves,
  not abuse.

## Future work
1. Wire `/search` into `/api/analyze` so reports cite retrieved evidence.
2. Run NLI + LLM-as-a-judge on the saved answers, add a human-labelled sample and measure
   judge–human agreement; try a larger generator or constrained decoding for citations.
3. A tool-calling agent (retrieval + calculator) with step-level logging.
4. Fix the two failure clusters: cross-lingual (query translation, weighted RRF) and
   unaccented queries (diacritic restoration before re-ranking).
5. Fine-tune the embedder or re-ranker on in-domain (query, passage) pairs; train the intent
   models longer; LoRA on an LLM with a GPU.
6. Serving: batch re-ranker inference, ONNX / int8 quantization; vLLM if a self-hosted
   generator is added.

See [`docs/fundamentals.md`](docs/fundamentals.md) for the concepts behind each step.

## License
Code: MIT. Corpus: Wikipedia articles under CC BY-SA 4.0 (revision ids and URLs in
`ai-core/data/corpus/*.json`).
