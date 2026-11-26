"""Intent classification on top of multilingual-e5-small, three ways.

1. Frozen encoder + logistic regression (no gradient through the Transformer).
2. LoRA: freeze every encoder weight, learn low-rank updates for the attention
   query/value projections plus a linear head.
3. Full fine-tune: train all Transformer layers + head (the 250k x 384 word
   embedding matrix stays frozen: it is 96M of the 118M parameters and is
   rarely worth updating on 9k short sentences).

LoRA in one line: instead of learning a full update dW (d x d) for a weight
matrix W, learn dW = B @ A with A (r x d) and B (d x r), r << d. Only A and B
are trained, W is frozen; the output is W x + (alpha / r) * B A x.
With d = 384 and r = 8 that is 6,144 parameters per matrix instead of 147,456.
"""

from __future__ import annotations

import torch
from torch import nn

MODEL_NAME = "intfloat/multilingual-e5-small"


def mean_pool(hidden: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    """Average token vectors, ignoring padding.

    hidden: (batch, seq, dim); mask: (batch, seq) with 1 for real tokens.
    """
    mask = mask.unsqueeze(-1).to(hidden.dtype)
    return (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)


class IntentClassifier(nn.Module):
    def __init__(self, encoder: nn.Module, hidden_size: int, num_labels: int, dropout: float = 0.1):
        super().__init__()
        self.encoder = encoder
        self.dropout = nn.Dropout(dropout)
        self.head = nn.Linear(hidden_size, num_labels)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        out = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        pooled = mean_pool(out.last_hidden_state, attention_mask)
        return self.head(self.dropout(pooled))  # logits: (batch, num_labels)


def count_parameters(model: nn.Module) -> tuple[int, int]:
    total = sum(p.numel() for p in model.parameters())
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    return trainable, total


def build_model(num_labels: int, mode: str, lora_rank: int = 8) -> IntentClassifier:
    from transformers import AutoModel

    encoder = AutoModel.from_pretrained(MODEL_NAME)
    if mode == "lora":
        from peft import LoraConfig, get_peft_model

        config = LoraConfig(
            r=lora_rank,
            lora_alpha=2 * lora_rank,
            lora_dropout=0.1,
            target_modules=["query", "value"],
        )
        encoder = get_peft_model(encoder, config)  # freezes the base weights
    elif mode == "full":
        encoder.embeddings.word_embeddings.weight.requires_grad = False
    else:
        raise ValueError(f"unknown mode {mode!r}")
    return IntentClassifier(encoder, encoder.config.hidden_size, num_labels)
