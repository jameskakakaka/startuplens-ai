import pytest

from startuplens_rag.chunking import _windows, fixed_size_chunks, section_chunks
from startuplens_rag.ingest import Document, remove_boilerplate


def make_doc(text: str) -> Document:
    return Document("en:T", "en", "T", "https://x", 1, text)


def test_windows_overlap_and_cover_everything():
    words = [str(i) for i in range(10)]
    windows = _windows(words, size=4, overlap=1)
    assert windows == [["0", "1", "2", "3"], ["3", "4", "5", "6"], ["6", "7", "8", "9"]]


@pytest.mark.parametrize("size,overlap", [(0, 0), (4, 4), (4, -1)])
def test_windows_reject_bad_params(size, overlap):
    with pytest.raises(ValueError):
        _windows(["a"], size, overlap)


def test_fixed_chunks_drop_headings():
    doc = make_doc("one two\n== History ==\nthree four five")
    chunks = fixed_size_chunks(doc, size=3, overlap=1)
    assert [c.text for c in chunks] == ["one two three", "three four five"]


def test_section_chunks_respect_headings_and_carry_section_title():
    doc = make_doc("lead text here\n== Usage ==\npara one\npara two")
    chunks = section_chunks(doc, max_words=50)
    assert [(c.section, c.text) for c in chunks] == [
        ("", "lead text here"),
        ("Usage", "para one para two"),
    ]
    assert chunks[1].embed_text.startswith("T — Usage\n")


def test_section_chunks_split_long_paragraph():
    doc = make_doc(" ".join(f"w{i}" for i in range(25)))
    chunks = section_chunks(doc, max_words=10)
    assert all(len(c.text.split()) <= 10 for c in chunks)
    assert chunks[0].text.split()[0] == "w0" and chunks[-1].text.split()[-1] == "w24"


def test_remove_boilerplate_drops_nested_reference_sections():
    text = "body\n== See also ==\nlink\n=== Sub ===\nmore\n== Usage ==\nkeep"
    assert remove_boilerplate(text) == "body\n== Usage ==\nkeep"
