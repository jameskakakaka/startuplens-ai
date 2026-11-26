from datetime import date

import pytest
from pydantic import ValidationError

from startuplens_rag.receipts import Receipt, cer, extract_fields, levenshtein, parse_amount


def test_levenshtein_and_cer():
    assert levenshtein("kitten", "sitting") == 3
    assert levenshtein("", "abc") == 3
    assert cer("Tổng cộng", "Tổng cộng") == 0.0
    assert cer("Tong cong", "Tổng cộng") == pytest.approx(2 / 9)


@pytest.mark.parametrize(
    "text,expected",
    [("125.000đ", 125000), ("1,250,000 VND", 1250000), ("229 000", 229000), ("abc", None)],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


def test_extract_fields_with_ocr_style_noise():
    lines = [
        "CỬA HÀNG ĐIỆN MÁY ĐÔNG Á",
        "Ngày: 19/03/2026 Giờ: 16:03",
        "Cơm sườn bì chả x3 150.000đ",
        "TONG CONG:",  # OCR lost the accents and split the amount onto the next line
        "229.000đ",
    ]
    fields = extract_fields(lines)
    assert fields == {
        "merchant": "CỬA HÀNG ĐIỆN MÁY ĐÔNG Á",
        "date": date(2026, 3, 19),
        "total_vnd": 229000,
    }
    Receipt(**fields)


def test_invalid_date_is_skipped_and_schema_rejects_missing_total():
    fields = extract_fields(["SHOP", "Ngày: 31/02/2026", "Tổng cộng: --"])
    assert fields["date"] is None and fields["total_vnd"] is None
    with pytest.raises(ValidationError):
        Receipt(**fields)
