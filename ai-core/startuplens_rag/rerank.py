"""Cross-encoder re-ranking.

Bi-encoder (embeddings): query and chunk are encoded SEPARATELY, compared by
cosine. Fast — chunk vectors are precomputed — but the model never sees the
two texts together.

Cross-encoder: query and chunk go through the Transformer TOGETHER
("[CLS] query [SEP] chunk"), so attention can match words across them. More
accurate, but needs one forward pass per (query, chunk) pair, so we only run
it on the top-N candidates from the first stage.
"""

from __future__ import annotations

DEFAULT_RERANKER = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"  # multilingual


class CrossEncoderReranker:
    def __init__(self, model_name: str = DEFAULT_RERANKER):
        self.model_name = model_name
        self._model = None

    @property
    def model(self):
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name, device="cpu", max_length=512)
        return self._model

    def scores(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        return [float(s) for s in self.model.predict([(query, p) for p in passages])]
