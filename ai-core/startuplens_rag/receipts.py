"""OCR -> information extraction for Vietnamese receipts.

Pipeline:
  image --EasyOCR--> text boxes --sort by position--> lines
        --rules--> {merchant, date, total} --Pydantic--> validated Receipt

Extraction is rule-based on purpose: the fields have strong, checkable
formats (dates, amounts after a "TỔNG CỘNG" keyword), and rules are
transparent. The Pydantic schema rejects impossible values (bad dates,
non-positive totals) so OCR errors fail loudly instead of passing silently.
"""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field, field_validator

from .text import normalize, strip_diacritics


class Receipt(BaseModel):
    merchant: str = Field(min_length=2, max_length=100)
    date: date
    total_vnd: int = Field(gt=0, lt=1_000_000_000)

    @field_validator("merchant")
    @classmethod
    def clean_merchant(cls, value: str) -> str:
        return normalize(value)


# ---------------------------------------------------------------- OCR

def ocr_lines(reader, image) -> list[str]:
    """Run EasyOCR and group boxes into lines by their vertical centre."""
    boxes = reader.readtext(image, detail=1, paragraph=False)
    items = []
    for corners, text, _conf in boxes:
        ys = [p[1] for p in corners]
        xs = [p[0] for p in corners]
        items.append((sum(ys) / 4, min(xs), max(ys) - min(ys), text))
    items.sort()
    lines: list[list[tuple[float, str]]] = []
    last_y = None
    for y, x, height, text in items:
        if last_y is None or abs(y - last_y) > 0.5 * height:
            lines.append([])
        lines[-1].append((x, text))
        last_y = y
    return [" ".join(t for _, t in sorted(line)) for line in lines]


# ---------------------------------------------------------------- extraction

_DATE = re.compile(r"(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{4})")
_AMOUNT = re.compile(r"(\d{1,3}(?:[.,\s]\d{3})+|\d{4,})")
_TOTAL_KEYS = ("tong cong", "tong tien", "thanh toan", "total")


def _fold(text: str) -> str:
    return strip_diacritics(text).lower()


_LETTER_O_NEAR_DIGIT = re.compile(r"(?<=[\d.,])[Oo]|[Oo](?=[\d.,]?\d)")


def fix_digit_confusions(text: str) -> str:
    """OCR often reads the digit 0 as the letter O in bold fonts: '229.OOOđ'.

    Replace O/o only when it touches a digit or a thousands separator, and
    repeat until stable so runs like 'OOO' convert left to right.
    Words such as 'CỘNG' or 'Ngày' are untouched.
    """
    while True:
        fixed = _LETTER_O_NEAR_DIGIT.sub("0", text)
        if fixed == text:
            return fixed
        text = fixed


def parse_amount(text: str) -> int | None:
    """'125.000đ' -> 125000. Vietnamese uses '.' (or ',') as thousands separator."""
    match = _AMOUNT.search(fix_digit_confusions(text))
    if not match:
        return None
    return int(re.sub(r"[.,\s]", "", match.group(1)))


def extract_fields(lines: list[str]) -> dict:
    merchant = lines[0].strip() if lines else ""

    found_date = None
    for line in lines:
        match = _DATE.search(line)
        if match:
            day, month, year = (int(g) for g in match.groups())
            try:
                found_date = date(year, month, day)
                break
            except ValueError:
                continue

    total = None
    for i, line in enumerate(lines):
        if any(key in _fold(line) for key in _TOTAL_KEYS):
            # Amount may be on the same line or, if OCR split it, the next one.
            total = parse_amount(line) or (parse_amount(lines[i + 1]) if i + 1 < len(lines)
                                           else None)
            if total:
                break
    return {"merchant": merchant, "date": found_date, "total_vnd": total}


# ---------------------------------------------------------------- metrics

def levenshtein(a: str, b: str) -> int:
    """Edit distance with a rolling 1-D DP table: O(len(a) * len(b)) time, O(len(b)) memory."""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1,            # deletion
                               current[j - 1] + 1,         # insertion
                               previous[j - 1] + (ca != cb)))  # substitution
        previous = current
    return previous[-1]


def strip_separator_lines(text: str) -> str:
    """Drop decorative rules like '-----' that carry no information."""
    return "\n".join(line for line in text.split("\n") if line.strip(" -=_*"))


def cer(predicted: str, reference: str) -> float:
    """Character error rate = edit distance / reference length (NFC, spaces collapsed)."""
    ref = " ".join(normalize(strip_separator_lines(reference)).split())
    hyp = " ".join(normalize(predicted).split())
    return levenshtein(hyp, ref) / max(1, len(ref))
