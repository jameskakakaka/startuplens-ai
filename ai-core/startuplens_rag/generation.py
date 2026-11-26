"""Local LLM generation and judging with Hugging Face transformers (CPU).

Generator: Qwen2.5-0.5B-Instruct, greedy decoding, answers with [n] citations.
Judge:     Qwen2.5-1.5B-Instruct, a DIFFERENT and larger model, to avoid the
           self-preference bias of a model grading its own outputs.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from pydantic import BaseModel, Field, ValidationError

from .grounding import NOT_FOUND, GroundedAnswer

GENERATOR_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"
JUDGE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"

SYSTEM_PROMPT = (
    "You are a careful assistant for startup and fintech due diligence. "
    "You answer only from the provided sources and always cite them."
)

_CITATION = re.compile(r"\[(\d+)\]")


@dataclass
class Generation:
    text: str
    new_tokens: int
    seconds: float


class LocalLLM:
    def __init__(self, model_name: str, dtype: str = "float32"):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.model_name = model_name
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModelForCausalLM.from_pretrained(
            model_name, dtype=getattr(torch, dtype)
        )
        self.model.eval()

    def chat(self, system: str, user: str, max_new_tokens: int = 200) -> Generation:
        import torch

        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        prompt = self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        inputs = self.tokenizer(prompt, return_tensors="pt")
        start = time.perf_counter()
        with torch.no_grad():
            output = self.model.generate(
                **inputs, max_new_tokens=max_new_tokens, do_sample=False,
                pad_token_id=self.tokenizer.eos_token_id,
            )
        new = output[0, inputs["input_ids"].shape[1] :]
        text = self.tokenizer.decode(new, skip_special_tokens=True).strip()
        return Generation(text, int(new.shape[0]), time.perf_counter() - start)


def parse_grounded_answer(text: str, num_sources: int) -> tuple[GroundedAnswer | None, str]:
    """Turn free text into the validated schema. Returns (answer, error)."""
    if NOT_FOUND in text and len(text.replace(NOT_FOUND, "").strip(" .\n")) < 20:
        text = NOT_FOUND
    citations = sorted({int(n) for n in _CITATION.findall(text)})
    try:
        return GroundedAnswer(answer=text, citations=citations, num_sources=num_sources), ""
    except ValidationError as error:
        return None, error.errors()[0]["msg"]


# ---------------------------------------------------------------- judge

JUDGE_SYSTEM = "You are a strict grader of question-answering systems. Reply with JSON only."

JUDGE_TEMPLATE = """Grade the ANSWER to the QUESTION.

SOURCES (the only information the answer may use):
{sources}

QUESTION: {question}
REFERENCE ANSWER (written by a human): {reference}
ANSWER TO GRADE: {answer}

Score two things from 1 to 5:
- faithfulness: 5 = every claim in the answer is supported by the SOURCES;
  1 = the answer mainly states things not in the sources.
- correctness: 5 = the answer gives the same facts as the REFERENCE ANSWER;
  1 = wrong or missing the key fact. Language and wording do not matter.

Reply with exactly this JSON and nothing else:
{{"faithfulness": <1-5>, "correctness": <1-5>, "reason": "<one short sentence>"}}"""


class JudgeVerdict(BaseModel):
    faithfulness: int = Field(ge=1, le=5)
    correctness: int = Field(ge=1, le=5)
    reason: str = Field(max_length=500)


_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def parse_verdict(text: str) -> JudgeVerdict | None:
    match = _JSON_OBJECT.search(text)
    if not match:
        return None
    try:
        return JudgeVerdict.model_validate(json.loads(match.group(0)))
    except (json.JSONDecodeError, ValidationError):
        return None
