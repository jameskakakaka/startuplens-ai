import pytest

from startuplens_rag.faithfulness import split_sentences
from startuplens_rag.generation import parse_grounded_answer, parse_verdict
from startuplens_rag.grounding import NOT_FOUND


def test_parse_grounded_answer_extracts_citations():
    answer, error = parse_grounded_answer("The ratio is 3:1 [2]. It is good [1][2].", 3)
    assert error == "" and answer.citations == [1, 2]


def test_parse_grounded_answer_rejects_bad_citation_and_missing_citation():
    assert parse_grounded_answer("It is 3:1 [7].", 3)[0] is None
    assert parse_grounded_answer("It is 3:1.", 3)[0] is None


def test_parse_grounded_answer_accepts_refusal_with_trailing_dot():
    answer, _ = parse_grounded_answer("NOT_FOUND.", 3)
    assert answer.answer == NOT_FOUND


def test_parse_verdict_tolerates_text_around_json():
    v = parse_verdict('Sure! {"faithfulness": 4, "correctness": 5, "reason": "ok"} done')
    assert (v.faithfulness, v.correctness) == (4, 5)
    assert parse_verdict('{"faithfulness": 9, "correctness": 1, "reason": "x"}') is None
    assert parse_verdict("no json here") is None


def test_split_sentences_drops_citations():
    assert split_sentences("Churn is 10% [1]. CAC uses wages [2].\nOk") == [
        "Churn is 10%.",
        "CAC uses wages.",
    ]


def test_mean_pool_ignores_padding():
    torch = pytest.importorskip("torch")  # CI installs no torch
    from startuplens_rag.intent import mean_pool

    hidden = torch.tensor([[[1.0, 1.0], [3.0, 3.0], [100.0, 100.0]]])
    mask = torch.tensor([[1, 1, 0]])
    assert mean_pool(hidden, mask).tolist() == [[2.0, 2.0]]
