"""Show text -> tokens -> ids -> vector for multilingual-e5-small, and check
that chunks fit in the model's 512-token window.

Run: python scripts/show_tokenization.py
"""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from startuplens_rag.chunking import chunk_corpus  # noqa: E402
from startuplens_rag.embeddings import E5Embedder  # noqa: E402
from startuplens_rag.ingest import load_corpus  # noqa: E402

EXAMPLES = [
    "query: Chi phí thu hút khách hàng là gì?",
    "query: chi phi thu hut khach hang la gi?",
    "query: What is customer acquisition cost?",
]


def main() -> None:
    embedder = E5Embedder()
    tok = embedder.tokenizer

    for text in EXAMPLES:
        ids = tok(text)["input_ids"]
        print(f"\n{text!r}\n  {len(ids)} tokens: {tok.convert_ids_to_tokens(ids)}\n  ids: {ids}")

    vectors = np.stack([embedder._encode([t])[0] for t in EXAMPLES])
    print(f"\nvector shape per text: {vectors.shape[1]}, L2 norm: {np.linalg.norm(vectors[0]):.3f}")
    sims = vectors @ vectors.T
    print("cosine(vi, vi-no-accents) =", round(float(sims[0, 1]), 3))
    print("cosine(vi, en)            =", round(float(sims[0, 2]), 3))

    docs = load_corpus(ROOT / "data" / "corpus")
    for strategy in ("fixed", "section"):
        chunks = chunk_corpus(docs, strategy)
        counts = [len(tok(f"passage: {c.embed_text}")["input_ids"]) for c in chunks]
        over = sum(c > 512 for c in counts)
        by_lang = {
            lang: statistics.mean(
                n / max(1, len(c.text.split()))
                for c, n in zip(chunks, counts, strict=True)
                if c.doc_id.startswith(lang)
            )
            for lang in ("vi", "en")
        }
        print(
            f"\n[{strategy}] tokens per chunk: mean={statistics.mean(counts):.0f} "
            f"max={max(counts)}; chunks over 512 (truncated): {over}/{len(chunks)}; "
            f"tokens/word vi={by_lang['vi']:.2f} en={by_lang['en']:.2f}"
        )


if __name__ == "__main__":
    main()
