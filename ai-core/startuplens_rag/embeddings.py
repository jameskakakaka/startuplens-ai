"""Dense embeddings with a Hugging Face model (multilingual-e5-small).

text -> tokens -> token vectors -> one sentence vector:
1. The tokenizer (SentencePiece, shared with XLM-R) splits text into subword
   pieces and maps each to an integer id.
2. The 12-layer Transformer turns ids into contextual 384-dim vectors, one
   per token (self-attention lets every token look at every other token).
3. Mean pooling over tokens gives one vector per text; L2-normalizing it
   makes dot product == cosine similarity.

E5 was trained with prefixes: queries must start with "query: " and
documents with "passage: ". Forgetting them measurably hurts retrieval.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

import numpy as np

DEFAULT_MODEL = "intfloat/multilingual-e5-small"


class E5Embedder:
    def __init__(self, model_name: str = DEFAULT_MODEL, cache_dir: Path | None = None):
        self.model_name = model_name
        self.cache_dir = cache_dir
        self._model = None
        # Per-instance LRU cache for repeated queries (see bench_latency.py).
        self.embed_query = lru_cache(maxsize=1024)(self._embed_query_uncached)

    @property
    def model(self):
        if self._model is None:  # lazy: unit tests never load torch
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model

    @property
    def tokenizer(self):
        return self.model.tokenizer

    def _encode(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        vectors = self.model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return vectors.astype(np.float32)

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        """Embed documents, cached on disk by a hash of model + texts."""
        prefixed = [f"passage: {t}" for t in texts]
        cache_path = self._cache_path(prefixed)
        if cache_path and cache_path.exists():
            return np.load(cache_path)
        vectors = self._encode(prefixed)
        if cache_path:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            np.save(cache_path, vectors)
        return vectors

    def _embed_query_uncached(self, query: str) -> np.ndarray:
        return self._encode([f"query: {query}"])[0]

    def _cache_path(self, texts: list[str]) -> Path | None:
        if self.cache_dir is None:
            return None
        digest = hashlib.sha256()
        digest.update(self.model_name.encode())
        for text in texts:
            digest.update(text.encode())
            digest.update(b"\0")
        return self.cache_dir / f"emb-{digest.hexdigest()[:16]}.npy"
