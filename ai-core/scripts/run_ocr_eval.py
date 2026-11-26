"""Evaluate OCR + extraction on the synthetic receipts.

Metrics per condition (clean / noisy):
  CER          character error rate of the full OCR text vs ground truth
  field acc.   exact match of merchant (accent/case-insensitive), date, total
  schema pass  share of receipts whose extracted fields pass Pydantic validation

Run: python scripts/run_ocr_eval.py  ->  results/ocr_eval.json
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pydantic import ValidationError  # noqa: E402

from startuplens_rag.receipts import Receipt, cer, extract_fields, ocr_lines  # noqa: E402
from startuplens_rag.text import strip_diacritics  # noqa: E402


def same_text(a: str, b: str) -> bool:
    return " ".join(strip_diacritics(a).lower().split()) == " ".join(
        strip_diacritics(b).lower().split()
    )


def rate(rows: list[dict], key: str) -> float:
    return round(sum(r[key] for r in rows) / len(rows), 3)


def main() -> int:
    """--rescore: reuse OCR lines saved in results/ocr_eval.json (extraction-only changes)."""
    rescore = "--rescore" in sys.argv
    if rescore:
        saved = json.loads((ROOT / "results/ocr_eval.json").read_text("utf-8"))
        cached = {r["file"]: (r["ocr_lines"], r["seconds"]) for r in saved["rows"]}
    else:
        import easyocr

        reader = easyocr.Reader(["vi", "en"], gpu=False, verbose=False)
    labels = [
        json.loads(x) for x in (ROOT / "data/receipts/labels.jsonl").read_text("utf-8").splitlines()
    ]
    rows = []
    for item in labels:
        if rescore:
            lines, seconds = cached[item["file"]]
        else:
            start = time.perf_counter()
            lines = ocr_lines(reader, str(ROOT / "data/receipts" / item["file"]))
            seconds = time.perf_counter() - start
        fields = extract_fields(lines)
        try:
            Receipt(**fields)
            schema_ok, schema_error = True, ""
        except ValidationError as error:
            schema_ok, schema_error = False, error.errors()[0]["loc"][0]
        rows.append(
            {
                "file": item["file"],
                "condition": item["condition"],
                "seconds": round(seconds, 2),
                "cer": round(cer("\n".join(lines), item["text"]), 4),
                "merchant_ok": same_text(fields["merchant"], item["merchant"]),
                "merchant_exact": fields["merchant"] == item["merchant"],
                "date_ok": fields["date"] is not None
                and fields["date"].isoformat() == item["date"],
                "total_ok": fields["total_vnd"] == item["total_vnd"],
                "schema_ok": schema_ok,
                "schema_error": schema_error,
                "predicted": {
                    **fields,
                    "date": fields["date"].isoformat() if fields["date"] else None,
                },
                "truth": {k: item[k] for k in ("merchant", "date", "total_vnd")},
                "ocr_lines": lines,
            }
        )
        print(
            f"{item['file']}: cer={rows[-1]['cer']:.3f} m={rows[-1]['merchant_ok']} "
            f"d={rows[-1]['date_ok']} t={rows[-1]['total_ok']} {seconds:.1f}s",
            flush=True,
        )

    summary = {}
    for condition in ("clean", "noisy"):
        sub = [r for r in rows if r["condition"] == condition]
        summary[condition] = {
            "n": len(sub),
            "mean_cer": round(statistics.mean(r["cer"] for r in sub), 4),
            "merchant_acc_folded": rate(sub, "merchant_ok"),
            "merchant_acc_exact": rate(sub, "merchant_exact"),
            "date_acc": rate(sub, "date_ok"),
            "total_acc": rate(sub, "total_ok"),
            "all_fields_acc": round(
                sum(r["merchant_ok"] and r["date_ok"] and r["total_ok"] for r in sub) / len(sub), 3
            ),
            "schema_pass": rate(sub, "schema_ok"),
            "mean_seconds": round(statistics.mean(r["seconds"] for r in sub), 2),
        }
    out = {"engine": "easyocr", "languages": ["vi", "en"], "summary": summary, "rows": rows}
    (ROOT / "results" / "ocr_eval.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), "utf-8"
    )
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
