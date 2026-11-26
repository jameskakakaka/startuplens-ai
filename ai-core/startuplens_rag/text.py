"""Text normalization and tokenization, with Vietnamese in mind.

Why NFC matters: Vietnamese letters like "ệ" can be stored as ONE code point
(precomposed, U+1EC7) or as THREE ("e" + combining dot below + combining
circumflex). They look identical but compare unequal, so BM25 would treat them
as different words. Normalizing everything to NFC fixes that.
"""

from __future__ import annotations

import re
import unicodedata

_SPACES = re.compile(r"[ \t ​]+")
_BLANK_LINES = re.compile(r"\n{3,}")
_WORD = re.compile(r"\w+", re.UNICODE)


def normalize(text: str) -> str:
    """NFC-normalize, collapse spaces, keep paragraph breaks."""
    text = unicodedata.normalize("NFC", text)
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", text).strip()


def strip_diacritics(text: str) -> str:
    """'Công nghệ' -> 'Cong nghe'. 'đ' is a separate letter, not a diacritic."""
    decomposed = unicodedata.normalize("NFD", text)
    without_marks = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return unicodedata.normalize("NFC", without_marks).replace("đ", "d").replace("Đ", "D")


def tokenize(text: str, fold_diacritics: bool = False) -> list[str]:
    """Lowercased word tokens for BM25.

    Vietnamese is written as space-separated syllables ("ngân hàng" = 2 tokens),
    so a regex word split is a reasonable baseline. A word segmenter
    (e.g. underthesea / VnCoreNLP) would join them into "ngân_hàng".
    """
    text = unicodedata.normalize("NFC", text).lower()
    if fold_diacritics:
        text = strip_diacritics(text)
    return _WORD.findall(text)
