"""End-to-end answer evaluation: retrieve -> abstain or generate -> judge.

Phases (each saves results/answers.jsonl so a crash does not lose work, and
only one model is in memory at a time — the machine has 7.6 GB RAM):
  1. retrieve: best config from the ablation (section chunks, hybrid + re-rank),
     top-3 chunks as context; abstain if top-1 re-ranker score < tau.
  2. generate: Qwen2.5-0.5B-Instruct, greedy, with [n] citations; parsed into
     the GroundedAnswer schema (citations must point to real sources).
  3. nli:      sentence-level faithfulness with mDeBERTa-xnli.
  4. judge:    Qwen2.5-1.5B-Instruct scores faithfulness and correctness 1-5.
Then `report` writes results/answer_eval.json.

No paid API calls. Run: python scripts/run_answer_eval.py all
"""

from __future__ import annotations

import gc
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ANSWERS = ROOT / "results" / "answers.jsonl"
TAU = -0.47  # from results/ablation.json, section/hybrid_rerank
TOP_K = 3


def load(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text("utf-8").splitlines() if x.strip()]


def save(rows: list[dict]) -> None:
    ANSWERS.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")


def phase_retrieve() -> None:
    from startuplens_rag.chunking import chunk_corpus
    from startuplens_rag.embeddings import E5Embedder
    from startuplens_rag.grounding import is_answerable
    from startuplens_rag.ingest import load_corpus
    from startuplens_rag.metrics import is_relevant
    from startuplens_rag.pipeline import Retriever
    from startuplens_rag.rerank import CrossEncoderReranker

    chunks = chunk_corpus(load_corpus(ROOT / "data/corpus"), "section")
    retriever = Retriever(chunks, E5Embedder(cache_dir=ROOT / "artifacts"), CrossEncoderReranker())
    rows = []
    for q in load(ROOT / "data/eval/gold.jsonl"):
        hits = retriever.search(q["question"], mode="hybrid_rerank", k=TOP_K).hits
        rows.append({
            **{k: v for k, v in q.items() if k != "answer"},
            "gold_answer": q["answer"],  # keep apart from the generated answer
            "contexts": [{"title": h.chunk.title, "url": h.chunk.url, "text": h.chunk.text,
                          "score": round(h.score, 3)} for h in hits],
            "context_has_evidence": any(is_relevant(h.chunk, q["doc_ids"], q["evidence"])
                                        for h in hits),
            "abstained": not is_answerable(hits, TAU),
        })
    save(rows)
    print(f"retrieved {len(rows)}; abstained {sum(r['abstained'] for r in rows)}")


def phase_generate() -> None:
    from startuplens_rag.chunking import Chunk
    from startuplens_rag.generation import (
        GENERATOR_MODEL,
        SYSTEM_PROMPT,
        LocalLLM,
        parse_grounded_answer,
    )
    from startuplens_rag.grounding import NOT_FOUND, build_grounded_prompt
    from startuplens_rag.pipeline import Hit

    rows = load(ANSWERS)
    # Resumable: rows that already have an answer are skipped.
    todo = [r for r in rows if "answer" not in r]
    for row in todo:
        if row["abstained"]:  # the gate refused: no model call needed
            row.update(answer=NOT_FOUND, citations=[], schema_error="", gen_tokens=0, gen_s=0.0)
    save(rows)  # bug fix: an abstained LAST row was never saved before
    if not any("answer" not in r for r in rows):
        return
    llm = LocalLLM(GENERATOR_MODEL)
    for i, row in enumerate(rows, 1):
        if "answer" in row:
            continue
        hits = [Hit(Chunk(str(n), "", c["title"], c["url"], "", c["text"]), c["score"])
                for n, c in enumerate(row["contexts"])]
        out = llm.chat(SYSTEM_PROMPT, build_grounded_prompt(row["question"], hits))
        parsed, error = parse_grounded_answer(out.text, len(hits))
        row.update(answer=out.text, citations=parsed.citations if parsed else [],
                   schema_error=error, gen_tokens=out.new_tokens, gen_s=round(out.seconds, 2))
        print(f"  [{i}/{len(rows)}] {out.new_tokens} tok {out.seconds:.1f}s "
              f"{'OK' if parsed else 'SCHEMA:' + error}", flush=True)
        save(rows)


def phase_nli() -> None:
    from startuplens_rag.faithfulness import NLIScorer, score_answer
    from startuplens_rag.grounding import NOT_FOUND

    rows = load(ANSWERS)
    scorer = NLIScorer()
    for row in rows:
        if row["answer"].strip() == NOT_FOUND:
            row["nli"] = None
            continue
        row["nli"] = score_answer(scorer, row["answer"], [c["text"] for c in row["contexts"]])
    save(rows)


def phase_judge() -> None:
    from startuplens_rag.generation import (
        JUDGE_MODEL,
        JUDGE_SYSTEM,
        JUDGE_TEMPLATE,
        LocalLLM,
        parse_verdict,
    )
    from startuplens_rag.grounding import NOT_FOUND

    rows = load(ANSWERS)
    llm = LocalLLM(JUDGE_MODEL, dtype="bfloat16")  # 3 GB in bf16; fp32 would not fit in RAM
    for i, row in enumerate(rows, 1):
        if row["answer"].strip() == NOT_FOUND or row["type"] == "no_answer":
            row["judge"] = None  # refusals and no-answer questions are scored by rule
            continue
        sources = "\n\n".join(f"[{n}] {c['text']}" for n, c in enumerate(row["contexts"], 1))
        prompt = JUDGE_TEMPLATE.format(sources=sources, question=row["question"],
                                       reference=row["gold_answer"], answer=row["answer"])
        out = llm.chat(JUDGE_SYSTEM, prompt, max_new_tokens=80)
        verdict = parse_verdict(out.text)
        row["judge"] = verdict.model_dump() if verdict else {"parse_error": out.text[:200]}
        print(f"  [{i}/{len(rows)}] judge {out.seconds:.1f}s {row['judge']}", flush=True)
        save(rows)


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 3) if xs else None


def phase_report() -> None:
    from startuplens_rag.grounding import NOT_FOUND

    rows = load(ANSWERS)
    answerable = [r for r in rows if r["type"] != "no_answer"]
    no_answer = [r for r in rows if r["type"] == "no_answer"]
    refused = lambda r: r["answer"].strip() == NOT_FOUND  # noqa: E731
    answered = [r for r in answerable if not refused(r)]
    judged = [r for r in answered if r.get("judge") and "faithfulness" in r["judge"]]
    nli_rows = [r for r in answered if r.get("nli") and r["nli"]["faithfulness"] is not None]
    gen_rows = [r for r in rows if r.get("gen_tokens")]

    report = {
        "n": len(rows),
        "abstention": {
            "no_answer_refused": f"{sum(map(refused, no_answer))}/{len(no_answer)}",
            "answerable_answered": f"{len(answered)}/{len(answerable)}",
            "refused_by_gate": sum(r["abstained"] for r in answerable),
            "refused_by_generator": sum(refused(r) and not r["abstained"] for r in answerable),
        },
        "schema_valid_rate": mean([0.0 if r.get("schema_error") else 1.0 for r in gen_rows]),
        "context_has_evidence_rate": mean([1.0 if r["context_has_evidence"] else 0.0
                                           for r in answerable]),
        "nli": {
            "answers_scored": len(nli_rows),
            "mean_faithfulness": mean([r["nli"]["faithfulness"] for r in nli_rows]),
            "answers_with_unsupported_sentence": sum(bool(r["nli"]["unsupported_sentences"])
                                                     for r in nli_rows),
        },
        "judge": {
            "answers_judged": len(judged),
            "parse_failures": sum(1 for r in answered if r.get("judge")
                                  and "parse_error" in r["judge"]),
            "mean_faithfulness_1to5": mean([r["judge"]["faithfulness"] for r in judged]),
            "mean_correctness_1to5": mean([r["judge"]["correctness"] for r in judged]),
        },
        "generation_speed": {
            "mean_new_tokens": mean([r["gen_tokens"] for r in gen_rows]),
            "mean_seconds": mean([r["gen_s"] for r in gen_rows]),
            "tokens_per_second": round(sum(r["gen_tokens"] for r in gen_rows)
                                       / max(1e-9, sum(r["gen_s"] for r in gen_rows)), 2),
        },
    }
    (ROOT / "results" / "answer_eval.json").write_text(json.dumps(report, indent=1), "utf-8")
    print(json.dumps(report, indent=1))


PHASES = {"retrieve": phase_retrieve, "generate": phase_generate, "nli": phase_nli,
          "judge": phase_judge, "report": phase_report}


def main() -> int:
    wanted = sys.argv[1:] or ["all"]
    names = list(PHASES) if wanted == ["all"] else wanted
    for name in names:
        start = time.perf_counter()
        print(f"== {name}", flush=True)
        PHASES[name]()
        gc.collect()
        print(f"== {name} done in {time.perf_counter() - start:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
