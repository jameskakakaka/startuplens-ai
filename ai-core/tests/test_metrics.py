from startuplens_rag.chunking import Chunk
from startuplens_rag.metrics import is_relevant, mean, recall_at_k, reciprocal_rank


def chunk(doc_id: str, text: str) -> Chunk:
    return Chunk("c", doc_id, "T", "u", "", text)


def test_relevance_needs_right_doc_and_evidence():
    c = chunk("vi:A", "Sắc lệnh số 15/SL thành lập ngân hàng")
    assert is_relevant(c, ["vi:A"], ["sac lenh so 15/SL"])  # accent/case-insensitive
    assert not is_relevant(c, ["vi:B"], ["sắc lệnh số 15/SL"])
    assert not is_relevant(c, ["vi:A"], ["Nghị định 53"])


def test_recall_and_rr():
    flags = [False, False, True, False]
    assert recall_at_k(flags, 2) == 0.0
    assert recall_at_k(flags, 3) == 1.0
    assert reciprocal_rank(flags) == 1 / 3
    assert reciprocal_rank([False]) == 0.0
    assert mean([1.0, 0.0]) == 0.5
