"""A wrong answer to a practice problem is worked as the chat first worked it (owner, 2026-12-13)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.modules.chat.card_grading import AnsweredCard, grading_note
from app.modules.chat.prompt_constants.practice import WORK_AS_BEFORE
from app.modules.chat.quiz_cards import PracticeCard
from app.modules.chat.quiz_values import Verdict

_CARD = PracticeCard(
    label="Exercise 1",
    question="Meron buys 5 chickens at $4 each and sells them at $6 each. How much was her profit?",
    options=("$12", "$10", "$5", "$30"),
    answer=1,
)


_BODY = '"label": "Exercise 1", "question": "Meron?", "options": ["$12", "$10"], "answer": 1'
_PRACTICE = "Have a go.\n\n```quiz\n{" + _BODY + ', "plain": true}\n```\n'
_LESSON = "### Lesson 1: Profit\n\n```quiz\n{" + _BODY + "}\n```\n"


@pytest.mark.parametrize(
    ("pick", "practice", "reworked"),
    [("d", True, True), ("b", True, False), ("d", False, False)],
)
def test_a_wrong_practice_answer_is_worked_as_before(
    pick: str, practice: bool, reworked: bool
) -> None:
    recent = [SimpleNamespace(role="assistant", content=_PRACTICE if practice else _LESSON)]
    note = str(grading_note([AnsweredCard(_CARD, pick, Verdict(1))], "D", recent))
    assert (WORK_AS_BEFORE in note) is reworked
    assert ("No Given, Required or worked layout" in note) is not reworked
