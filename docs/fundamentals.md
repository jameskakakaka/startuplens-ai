# Fundamentals, explained through this project

Each section explains one idea and points to the code that implements it.
Numbers quoted here come from `ai-core/results/ablation.json` or from
`ai-core/scripts/show_tokenization.py` (see the README for the commands).

---

## 1. Tokenization

A model never sees characters; it sees integer **token ids**.
`multilingual-e5-small` uses a SentencePiece vocabulary (~250k pieces, shared
with XLM-RoBERTa) that splits text into subwords:

- Frequent words stay whole; rare words are split into pieces
  (`▁Chi`, `▁phí`, …; `▁` marks a word start).
- The same vocabulary covers ~100 languages, which is why one model can embed
  both Vietnamese and English.
- Vietnamese without tone marks ("chi phi") tokenizes into *different* pieces
  than "chi phí", so the model has to have learned they are related.

Why it matters here: the model has a **512-token window**. Chunks are sized in
words (`ai-core/startuplens_rag/chunking.py`), so
`scripts/show_tokenization.py` measures tokens per word for each language and
counts how many chunks would be truncated.

## 2. Embeddings

An embedding maps a text to a fixed-length vector (384 numbers here) so that
texts with similar meaning are close together.

Pipeline in `embeddings.py`:
1. tokenize → ids
2. Transformer → one contextual vector per token
3. **mean pooling** → one vector per text
4. **L2 normalization** → length 1, so `dot(a, b) == cosine(a, b)`

E5 was trained with **prefixes** (`"query: "`, `"passage: "`): it learns an
asymmetric task (short question vs. long passage). Omitting them is a classic
silent bug.

## 3. Attention and Transformers (short)

For every token, self-attention computes a weighted average of all tokens'
*value* vectors; the weights come from how well this token's *query* matches
each other token's *key*: `softmax(QKᵀ / √d) · V`. Stacking layers lets
"bank" in "ngân hàng" pick up meaning from its neighbours. The √d keeps the
dot products from growing with dimension and saturating the softmax.

**Bi-encoder vs cross-encoder** (`rerank.py`):
- Bi-encoder (e5): query and passage are encoded *separately* → passage
  vectors can be precomputed → fast, but no token in the query ever attends to
  a token in the passage.
- Cross-encoder: `[query] [SEP] [passage]` go through the model *together* →
  full cross-attention → more accurate, but one forward pass per pair. Hence:
  retrieve ~20 candidates cheaply, re-rank only those.

## 4. Chunking trade-offs

| | Fixed-size + overlap | Section-aware |
|---|---|---|
| Code | `fixed_size_chunks` | `section_chunks` |
| Size | Uniform (200 words) | Varies (headings, paragraphs) |
| Boundaries | Cuts sentences and sections | Follows the author's structure |
| Duplicates | Overlap (40 words) repeats text | None |
| Context | Title only | Title + section header |

Too small → a chunk lacks the context to be recognised as relevant.
Too large → one vector averages several topics (dilution) and wastes the
generator's context window. The ablation measures the effect instead of
guessing.

## 5. BM25 vs dense retrieval

**BM25** (`retrieval.py`, written from the formula) scores exact term overlap:
- *IDF*: rare terms ("decacorn") count more than common ones ("công ty").
- *TF saturation* (`k1`): the 10th repetition adds little.
- *Length normalization* (`b`): long chunks don't win by size alone.

Strengths: exact names, numbers, codes ("15/SL", "ECML"); no model needed;
explainable. Weakness: no synonyms, no cross-lingual matching.

**Dense** (cosine over e5 vectors): matches meaning ("tỷ lệ rời bỏ" ↔
"churn rate") and works across languages. Weakness: can miss exact rare
tokens, and every query needs a model forward pass.

**Hybrid with RRF** (`rrf_fuse`): `score(d) = Σ 1 / (60 + rank_i(d))`. It uses
ranks, so the two incompatible score scales never need calibrating.

**Vietnamese specifics** (`text.py`):
- **NFC normalization**: "ệ" can be one code point or three; without NFC,
  identical-looking words don't match.
- **Diacritic folding for BM25**: users often type without tone marks. Folding
  both query and index lets "ngan hang" match "ngân hàng" (cost: "bán" and
  "bạn" also collide). The ablation has a `bm25_no_fold` row.
- **Word segmentation** is not done: Vietnamese is tokenized per syllable.
  A segmenter (underthesea, VnCoreNLP) would turn "ngân hàng" into one token
  and is a listed future step.

## 6. Re-ranking

See §3. In the eval, re-ranking changes the *order* within the top 20 hybrid
candidates, so it can raise Recall@1/MRR but can never raise Recall@20.

## 7. Evaluation

- **Recall@k** (hit rate): did any of the top-k chunks contain the gold
  evidence? This is what matters for a generator: it can only cite what it
  sees.
- **MRR**: `1 / rank` of the first relevant chunk, averaged. Rewards putting
  the evidence first.
- **Labels by evidence text, not chunk id** (`metrics.py`): one gold set works
  for every chunking strategy. Caveat: if a chunk boundary splits the evidence
  phrase, no chunk matches — reported as `label_coverage`.
- **Abstention accuracy**: can the top-1 score tell answerable from
  unanswerable questions? The threshold is chosen with **leave-one-out** so a
  question never helps pick the threshold it is scored with.

## 8. LLM-as-a-judge pitfalls (not run here — why it was left out)

Judge models show **position bias** (prefer the first answer), **verbosity
bias** (prefer longer answers), **self-preference** (prefer their own family's
outputs), and are sensitive to rubric wording. Mitigations: swap order and
average, fixed rubric with examples, a small human-labelled set to measure
judge-human agreement before trusting judge scores. No paid API calls were
made in this project, so **no judge numbers are reported**.

## 9. Hallucination

A RAG answer hallucinates when it states something not supported by the
retrieved sources. Defences here:
1. **Retrieve well** (measured: Recall@k).
2. **Abstain** when the best re-ranker score is low (`grounding.is_answerable`).
3. **Force citations** and **validate** them (`GroundedAnswer`: a non-refusal
   must cite ≥1 existing source).
4. Next step (not implemented): check each sentence of the answer against its
   cited chunk with an NLI / entailment model.

The main app (TypeScript) uses the same philosophy on the LLM side: data is
delimited and escaped as untrusted (`src/lib/ai/startup-analysis-prompt.ts`),
outputs are schema-validated twice (`src/schemas/analysis.ts`).

## 10. RAG vs fine-tuning

| Need | RAG | Fine-tuning |
|---|---|---|
| Fresh / changing facts | ✅ re-index | ❌ retrain |
| Citations / auditability | ✅ | ❌ |
| New output style or format | ⚠️ prompt | ✅ |
| Domain vocabulary in the retriever | ⚠️ | ✅ fine-tune the *embedder* |
| Cost to update | Low | High |

Rule of thumb: **knowledge → RAG; behaviour → fine-tuning**. They combine:
e.g. fine-tune the embedder or re-ranker on in-domain (query, passage) pairs,
keep facts in the index.
