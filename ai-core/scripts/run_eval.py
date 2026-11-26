"""Retrieval ablation on the gold set: chunking x retrieval mode.

Measures, for every answerable question:
  Recall@k (k = 1, 3, 5, 10) and MRR@10
and, for the abstention gate, how well the top-1 score separates answerable
from no-answer questions (threshold picked with leave-one-out, so the
reported accuracy is not tuned on the question it is scored on).

No paid API calls. Run: python scripts/run_eval.py
Outputs: results/ablation.json, results/ablation.md
"""

from __future__ import annotations

import itertools
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from startuplens_rag.chunking import chunk_corpus  # noqa: E402
from startuplens_rag.embeddings import E5Embedder  # noqa: E402
from startuplens_rag.ingest import load_corpus  # noqa: E402
from startuplens_rag.metrics import is_relevant, mean, recall_at_k, reciprocal_rank  # noqa: E402
from startuplens_rag.pipeline import MODES, Retriever  # noqa: E402
from startuplens_rag.rerank import CrossEncoderReranker  # noqa: E402

KS = (1, 3, 5, 10)
DEPTH = 10


def load_gold() -> list[dict]:
    lines = (ROOT / "data" / "eval" / "gold.jsonl").read_text("utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def loo_threshold_accuracy(pos: list[float], neg: list[float]) -> float:
    """Leave-one-out accuracy of the rule 'answerable iff top1 >= t'.

    For each question, t is chosen on the OTHER questions (midpoints between
    sorted scores, maximizing accuracy), then applied to the held-out one.
    """
    items = [(s, True) for s in pos] + [(s, False) for s in neg]
    correct = 0
    for i, (score, label) in enumerate(items):
        rest = items[:i] + items[i + 1 :]
        values = sorted({s for s, _ in rest})
        candidates = [values[0] - 1] + [(a + b) / 2 for a, b in itertools.pairwise(values)]
        best = max(candidates, key=lambda t: sum((s >= t) == lab for s, lab in rest))
        correct += (score >= best) == label
    return correct / len(items)


def evaluate(retriever: Retriever, gold: list[dict], mode: str) -> dict:
    per_q, timings = [], defaultdict(list)
    for q in gold:
        start = time.perf_counter()
        result = retriever.search(q["question"], mode=mode, k=DEPTH)
        timings["total"].append((time.perf_counter() - start) * 1000)
        for name, ms in result.timings_ms.items():
            timings[name].append(ms)
        flags = [is_relevant(h.chunk, q["doc_ids"], q["evidence"]) for h in result.hits]
        per_q.append(
            {
                "id": q["id"],
                "type": q["type"],
                "question": q["question"],
                "top1_score": result.hits[0].score if result.hits else float("-inf"),
                "top1": f"{result.hits[0].chunk.title} / {result.hits[0].chunk.section}"
                if result.hits
                else None,
                "first_relevant_rank": next((i + 1 for i, f in enumerate(flags) if f), None),
                "flags": flags,
            }
        )

    answerable = [r for r in per_q if r["type"] != "no_answer"]
    summary = {f"recall@{k}": mean([recall_at_k(r["flags"], k) for r in answerable]) for k in KS}
    summary["mrr@10"] = mean([reciprocal_rank(r["flags"]) for r in answerable])

    by_type: dict[str, dict] = {}
    for qtype in sorted({r["type"] for r in answerable}):
        rows = [r for r in answerable if r["type"] == qtype]
        by_type[qtype] = {
            "n": len(rows),
            "recall@5": mean([recall_at_k(r["flags"], 5) for r in rows]),
            "mrr@10": mean([reciprocal_rank(r["flags"]) for r in rows]),
        }

    pos = [r["top1_score"] for r in answerable]
    neg = [r["top1_score"] for r in per_q if r["type"] == "no_answer"]
    abstain = {
        "mean_top1_answerable": mean(pos),
        "mean_top1_no_answer": mean(neg),
        "loo_accuracy": loo_threshold_accuracy(pos, neg),
    }
    latency = {name: mean(values) for name, values in timings.items()}
    return {
        "summary": summary,
        "by_type": by_type,
        "abstain": abstain,
        "latency_ms": latency,
        "per_question": per_q,
    }


def label_coverage(chunks, gold) -> float:
    """Share of answerable questions with >= 1 relevant chunk (evidence not split)."""
    answerable = [q for q in gold if q["type"] != "no_answer"]
    covered = [
        q for q in answerable if any(is_relevant(c, q["doc_ids"], q["evidence"]) for c in chunks)
    ]
    return len(covered) / len(answerable)


def to_markdown(results: dict) -> str:
    lines = [
        "| Chunking | Mode | R@1 | R@3 | R@5 | R@10 | MRR@10 | Abstain acc (LOO) | ms/query |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for key, res in results["runs"].items():
        strategy, mode = key.split("/")
        s = res["summary"]
        lines.append(
            f"| {strategy} | {mode} | {s['recall@1']:.2f} | {s['recall@3']:.2f} | "
            f"{s['recall@5']:.2f} | {s['recall@10']:.2f} | {s['mrr@10']:.3f} | "
            f"{res['abstain']['loo_accuracy']:.2f} | {res['latency_ms']['total']:.0f} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    docs = load_corpus(ROOT / "data" / "corpus")
    gold = load_gold()
    embedder = E5Embedder(cache_dir=ROOT / "artifacts")
    reranker = CrossEncoderReranker()
    reranker.scores("warm up", ["load the model before timing anything"])

    results: dict = {"n_questions": len(gold), "corpus_docs": len(docs), "runs": {}, "chunks": {}}
    for strategy in ("fixed", "section"):
        chunks = chunk_corpus(docs, strategy)
        results["chunks"][strategy] = {
            "count": len(chunks),
            "label_coverage": label_coverage(chunks, gold),
        }
        start = time.perf_counter()
        retriever = Retriever(chunks, embedder=embedder, reranker=reranker)
        print(f"[{strategy}] {len(chunks)} chunks indexed in {time.perf_counter() - start:.1f}s")

        for mode in MODES:
            # Fair latency: no query-embedding cache hits carried across modes.
            embedder.embed_query.cache_clear()
            res = evaluate(retriever, gold, mode)
            results["runs"][f"{strategy}/{mode}"] = res
            s = res["summary"]
            print(
                f"  {mode:14s} R@1={s['recall@1']:.2f} R@5={s['recall@5']:.2f} "
                f"MRR={s['mrr@10']:.3f} abstainLOO={res['abstain']['loo_accuracy']:.2f}"
            )

        # Extra ablation: BM25 without diacritic folding.
        plain = Retriever(chunks, embedder=None, fold_diacritics=False)
        results["runs"][f"{strategy}/bm25_no_fold"] = evaluate(plain, gold, "bm25")

    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    (out_dir / "ablation.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), "utf-8"
    )
    (out_dir / "ablation.md").write_text(to_markdown(results), "utf-8")
    print(to_markdown(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
