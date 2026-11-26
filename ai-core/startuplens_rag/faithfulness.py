"""Sentence-level faithfulness with an NLI model (hallucination detection).

Natural Language Inference: given a PREMISE and a HYPOTHESIS, classify as
entailment / neutral / contradiction. For each sentence of an answer we ask:
does any retrieved chunk ENTAIL it? A sentence no chunk entails is flagged as
unsupported — a likely hallucination.

faithfulness(answer) = supported sentences / all sentences
(the same definition RAGAS uses, with an NLI model instead of an LLM judge).

Model: MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7, trained on
NLI in 100+ languages including Vietnamese.
"""

from __future__ import annotations

import re

NLI_MODEL = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_CITATION = re.compile(r"\s*\[\d+\]")


def split_sentences(text: str, min_chars: int = 8) -> list[str]:
    """Split on sentence punctuation/newlines and drop [n] citation markers."""
    parts = (_CITATION.sub("", p).strip(" -•*") for p in _SENTENCE_END.split(text))
    return [p for p in parts if len(p) >= min_chars]


class NLIScorer:
    def __init__(self, model_name: str = NLI_MODEL):
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModelForSequenceClassification.from_pretrained(model_name)
        self.model.eval()
        labels = {v.lower(): k for k, v in self.model.config.id2label.items()}
        self.entail_idx = labels["entailment"]

    def entailment(self, premises: list[str], hypothesis: str) -> list[float]:
        import torch

        batch = self.tokenizer(premises, [hypothesis] * len(premises), truncation="only_first",
                               max_length=512, padding=True, return_tensors="pt")
        with torch.no_grad():
            probs = self.model(**batch).logits.softmax(dim=-1)
        return probs[:, self.entail_idx].tolist()


def score_answer(scorer: NLIScorer, answer: str, contexts: list[str],
                 threshold: float = 0.5) -> dict:
    sentences = split_sentences(answer)
    details = []
    for sentence in sentences:
        best = max(scorer.entailment(contexts, sentence)) if contexts else 0.0
        details.append({"sentence": sentence, "entailment": round(best, 3),
                        "supported": best >= threshold})
    supported = sum(d["supported"] for d in details)
    return {
        "faithfulness": supported / len(details) if details else None,
        "unsupported_sentences": [d["sentence"] for d in details if not d["supported"]],
        "details": details,
    }
