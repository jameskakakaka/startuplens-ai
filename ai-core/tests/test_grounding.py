import pytest
from pydantic import ValidationError

from startuplens_rag.chunking import Chunk
from startuplens_rag.grounding import (
    NOT_FOUND,
    GroundedAnswer,
    build_grounded_prompt,
    is_answerable,
)
from startuplens_rag.pipeline import Hit

HITS = [Hit(Chunk("c1", "en:A", "Churn rate", "https://a", "", "Churn is 10%."), 3.2)]


def test_prompt_numbers_sources_and_explains_refusal():
    prompt = build_grounded_prompt("What is churn?", HITS)
    assert "[1] Churn rate (https://a)" in prompt
    assert NOT_FOUND in prompt


def test_abstain_below_threshold():
    assert is_answerable(HITS, threshold=1.0)
    assert not is_answerable(HITS, threshold=5.0)
    assert not is_answerable([], threshold=-99)


def test_answer_must_cite_existing_source():
    GroundedAnswer(answer="Churn is 10% [1].", citations=[1], num_sources=1)
    GroundedAnswer(answer=NOT_FOUND, citations=[], num_sources=1)
    with pytest.raises(ValidationError):
        GroundedAnswer(answer="Churn is 10%.", citations=[], num_sources=1)
    with pytest.raises(ValidationError):
        GroundedAnswer(answer="Churn is 10% [3].", citations=[3], num_sources=1)
