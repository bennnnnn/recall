"""A multiple-choice question is one request: its options are no parts of the worked layout.

STEM round, 2026-12-06: "What is the derivative of ln(x²) at x = 2? A) 1  B) 1/2  C) 2  D) 1/4"
(lena n127) and "a coin is flipped 3 times. P(3 heads)? A) 1/3 B) 1/6 C) 1/8 D) 1/2" (ravi
n32) were laid out as parts (a) to (d), one working and one card per option, three of them
for a wrong option.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.chat.prompt_constants.worked import WORKED_PARTS_NOTE
from app.modules.chat.worked.worked_turn import with_worked_contract, worked_layout

_SETTINGS = Settings(worked_layout_enabled=True)


@pytest.mark.parametrize(
    "question",
    [
        "What is the derivative of ln(x²) at x = 2? A) 1  B) 1/2  C) 2  D) 1/4",
        "a coin is flipped 3 times. P(3 heads)? A) 1/3 B) 1/6 C) 1/8 D) 1/2",
    ],
)
def test_options_are_one_question_in_the_worked_layout(question: str) -> None:
    layout = worked_layout(
        question, "math", _SETTINGS, answered=False, lightweight=False, several_requests=False
    )
    assert layout is not None
    assert layout.question_parts == ()
    prompt = with_worked_contract([{"role": "user", "content": question}], layout)
    assert not any(str(message["content"]).startswith(WORKED_PARTS_NOTE) for message in prompt)


def test_a_question_in_parts_keeps_them() -> None:
    question = (
        "A ball is thrown up at 20 m/s. (a) Find its max height. (b) Find its time of flight."
    )
    layout = worked_layout(
        question, "physics", _SETTINGS, answered=False, lightweight=False, several_requests=False
    )
    assert layout is not None
    assert layout.question_parts == ("Find its max height.", "Find its time of flight.")
