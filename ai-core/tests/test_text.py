import unicodedata

from startuplens_rag.text import normalize, strip_diacritics, tokenize


def test_nfc_makes_decomposed_vietnamese_equal():
    composed = "Công nghệ"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed  # different code points, same glyphs
    assert normalize(decomposed) == composed
    assert tokenize(decomposed) == tokenize(composed) == ["công", "nghệ"]


def test_strip_diacritics_handles_d_stroke():
    assert strip_diacritics("Ngân hàng Nhà nước Đông Dương") == "Ngan hang Nha nuoc Dong Duong"


def test_fold_lets_unaccented_query_match():
    assert tokenize("ngân hàng", fold_diacritics=True) == tokenize("ngan hang")


def test_normalize_keeps_paragraphs_and_collapses_spaces():
    assert normalize("a   b\n\n\n\nc  ") == "a b\n\nc"
