"""HTTP latency / throughput benchmark for a running server.

Sends every gold question N times with C concurrent clients and reports
p50 / p95 latency and requests per second, per retrieval mode.

Pass 1 ("cold") uses each question once: no query-embedding cache hits.
Pass 2 ("warm") repeats the same questions: the LRU cache in E5Embedder
skips the query forward pass. The difference is the cache's effect.

Run (server must be up on :8000):
  python scripts/bench_latency.py --mode hybrid --concurrency 4
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(p / 100 * len(ordered)) - 1))
    return ordered[index]


async def run_pass(client, url, questions, mode, concurrency) -> dict:
    semaphore = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    errors: dict[int, int] = {}

    async def one(question: str) -> None:
        async with semaphore:
            start = time.perf_counter()
            response = await client.post(url, json={"query": question, "mode": mode, "k": 5})
            if response.status_code == 200:
                latencies.append((time.perf_counter() - start) * 1000)
            else:  # e.g. 504 when the server-side deadline is exceeded
                errors[response.status_code] = errors.get(response.status_code, 0) + 1

    start = time.perf_counter()
    await asyncio.gather(*(one(q) for q in questions))
    wall = time.perf_counter() - start
    if not latencies:
        return {"n": 0, "errors": errors}
    return {
        "n": len(latencies),
        "errors": errors,
        "p50_ms": round(percentile(latencies, 50), 1),
        "p95_ms": round(percentile(latencies, 95), 1),
        "mean_ms": round(statistics.mean(latencies), 1),
        "rps": round(len(latencies) / wall, 2),
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000/search")
    parser.add_argument("--mode", default="hybrid")
    parser.add_argument("--concurrency", type=int, default=1)
    args = parser.parse_args()

    gold = [json.loads(line) for line in (ROOT / "data/eval/gold.jsonl").read_text().splitlines()]
    questions = [q["question"] for q in gold]

    async with httpx.AsyncClient(timeout=60) as client:
        cold = await run_pass(client, args.url, questions, args.mode, args.concurrency)
        warm = await run_pass(client, args.url, questions, args.mode, args.concurrency)
    print(json.dumps({"mode": args.mode, "concurrency": args.concurrency,
                      "cold": cold, "warm": warm}))


if __name__ == "__main__":
    asyncio.run(main())
