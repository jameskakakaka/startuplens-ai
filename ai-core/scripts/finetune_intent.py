"""Fine-tune multilingual-e5-small for banking intent detection (BANKING77).

Compares: frozen embeddings + logistic regression, LoRA, full fine-tune.
Then tests zero-shot cross-lingual transfer on hand-written Vietnamese
utterances (data/intent/vi_test.jsonl) — the model never sees Vietnamese
training examples.

Split: BANKING77 train (10,003) -> 90% train / 10% validation (stratified,
seed 42); the official test split (3,080) is used once, at the end, for the
checkpoint with the best validation macro-F1.

Run: python scripts/finetune_intent.py [--epochs 3] [--modes frozen,lora,full]
Output: results/intent.json
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split
from torch.nn.functional import cross_entropy

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from startuplens_rag.intent import MODEL_NAME, build_model, count_parameters  # noqa: E402

SEED = 42
MAX_LEN = 64
PREFIX = "query: "  # e5 convention for short queries


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def load_data():
    from datasets import load_dataset

    ds = load_dataset("PolyAI/banking77")
    names = ds["train"].features["label"].names
    texts, labels = ds["train"]["text"], ds["train"]["label"]
    tr_x, va_x, tr_y, va_y = train_test_split(
        texts, labels, test_size=0.1, stratify=labels, random_state=SEED
    )
    vi_rows = [
        json.loads(line)
        for line in (ROOT / "data/intent/vi_test.jsonl").read_text("utf-8").splitlines()
    ]
    unknown = {r["label"] for r in vi_rows} - set(names)
    if unknown:
        raise ValueError(f"unknown labels in vi_test: {unknown}")
    vi_x = [r["text"] for r in vi_rows]
    vi_y = [names.index(r["label"]) for r in vi_rows]
    return (
        names,
        (tr_x, tr_y),
        (va_x, va_y),
        (ds["test"]["text"], ds["test"]["label"]),
        (vi_x, vi_y),
    )


def scores(y_true, y_pred, labels_present=None) -> dict:
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(
            float(
                f1_score(y_true, y_pred, average="macro", labels=labels_present, zero_division=0)
            ),
            4,
        ),
    }


def run_frozen(train, val, test, vi) -> dict:
    from sentence_transformers import SentenceTransformer

    encoder = SentenceTransformer(MODEL_NAME, device="cpu")

    def embed(texts):
        return encoder.encode(
            [PREFIX + t for t in texts],
            batch_size=64,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

    start = time.perf_counter()
    clf = LogisticRegression(max_iter=3000, C=10.0)
    clf.fit(embed(train[0]), train[1])
    train_s = time.perf_counter() - start
    vi_labels = sorted(set(vi[1]))
    return {
        "trainable_params": clf.coef_.size + clf.intercept_.size,
        "train_seconds": round(train_s, 1),
        "val": scores(val[1], clf.predict(embed(val[0]))),
        "test": scores(test[1], clf.predict(embed(test[0]))),
        "vi_zero_shot": scores(vi[1], clf.predict(embed(vi[0])), vi_labels),
    }


@torch.no_grad()
def predict(model, tokenizer, texts, batch_size: int = 64) -> list[int]:
    model.eval()
    preds: list[int] = []
    for i in range(0, len(texts), batch_size):
        batch = tokenizer(
            [PREFIX + t for t in texts[i : i + batch_size]],
            padding=True,
            truncation=True,
            max_length=MAX_LEN,
            return_tensors="pt",
        )
        logits = model(batch["input_ids"], batch["attention_mask"])
        preds.extend(logits.argmax(dim=-1).tolist())
    return preds


def run_trainable(mode, num_labels, train, val, test, vi, epochs, lr, batch_size=32) -> dict:
    from transformers import AutoTokenizer, get_linear_schedule_with_warmup

    set_seed(SEED)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    model = build_model(num_labels, mode)
    trainable, total = count_parameters(model)
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=lr, weight_decay=0.01)
    steps = epochs * ((len(train[0]) + batch_size - 1) // batch_size)
    scheduler = get_linear_schedule_with_warmup(optimizer, int(0.06 * steps), steps)

    history, best_f1, best_state = [], -1.0, None
    start = time.perf_counter()
    order = list(range(len(train[0])))
    for epoch in range(1, epochs + 1):
        model.train()
        random.shuffle(order)
        running = 0.0
        for i in range(0, len(order), batch_size):
            idx = order[i : i + batch_size]
            batch = tokenizer(
                [PREFIX + train[0][j] for j in idx],
                padding=True,
                truncation=True,
                max_length=MAX_LEN,
                return_tensors="pt",
            )
            targets = torch.tensor([train[1][j] for j in idx])

            logits = model(batch["input_ids"], batch["attention_mask"])  # 1. forward
            loss = cross_entropy(logits, targets)  # 2. loss
            optimizer.zero_grad()
            loss.backward()  # 3. backprop
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            optimizer.step()  # 4. update
            scheduler.step()
            running += loss.item() * len(idx)

        val_scores = scores(val[1], predict(model, tokenizer, val[0]))
        history.append(
            {
                "epoch": epoch,
                "train_loss": round(running / len(order), 4),
                **val_scores,
                "elapsed_s": round(time.perf_counter() - start, 1),
            }
        )
        print(f"  [{mode}] epoch {epoch}: {history[-1]}", flush=True)
        if val_scores["macro_f1"] > best_f1:  # model selection on VALIDATION only
            best_f1 = val_scores["macro_f1"]
            best_state = copy.deepcopy({k: v for k, v in model.state_dict().items()})

    model.load_state_dict(best_state)
    vi_labels = sorted(set(vi[1]))
    return {
        "trainable_params": trainable,
        "total_params": total,
        "trainable_pct": round(100 * trainable / total, 3),
        "lr": lr,
        "epochs": epochs,
        "train_seconds": round(time.perf_counter() - start, 1),
        "history": history,
        "val": scores(val[1], predict(model, tokenizer, val[0])),
        "test": scores(test[1], predict(model, tokenizer, test[0])),
        "vi_zero_shot": scores(vi[1], predict(model, tokenizer, vi[0]), vi_labels),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--modes", default="frozen,lora,full")
    args = parser.parse_args()
    torch.set_num_threads(max(1, torch.get_num_threads()))

    names, train, val, test, vi = load_data()
    print(
        f"train={len(train[0])} val={len(val[0])} test={len(test[0])} vi={len(vi[0])} "
        f"labels={len(names)}",
        flush=True,
    )
    results = {
        "dataset": "PolyAI/banking77",
        "model": MODEL_NAME,
        "seed": SEED,
        "sizes": {
            "train": len(train[0]),
            "val": len(val[0]),
            "test": len(test[0]),
            "vi": len(vi[0]),
            "vi_intents": len(set(vi[1])),
        },
        "runs": {},
    }
    out = ROOT / "results" / "intent.json"
    for mode in args.modes.split(","):
        print(f"== {mode}", flush=True)
        if mode == "frozen":
            results["runs"][mode] = run_frozen(train, val, test, vi)
        else:
            lr = 5e-4 if mode == "lora" else 5e-5
            results["runs"][mode] = run_trainable(
                mode, len(names), train, val, test, vi, args.epochs, lr
            )
        print(
            json.dumps({k: v for k, v in results["runs"][mode].items() if k != "history"}),
            flush=True,
        )
        out.write_text(json.dumps(results, indent=1), "utf-8")  # save after each mode
    return 0


if __name__ == "__main__":
    sys.exit(main())
