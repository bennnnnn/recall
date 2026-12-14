"""A wrong answer to a practice problem is worked as the chat first worked it (owner, 2026-12-13)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

from app.modules.chat.card_grading import AnsweredCard, graded_wrong, grading_note
from app.modules.chat.prompt_constants.practice import WORK_AS_BEFORE
from app.modules.chat.quiz_cards import PracticeCard
from app.modules.chat.quiz_values import Verdict

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

_CARD = PracticeCard(
    label="Exercise 1",
    question="Meron buys 5 chickens at $4 each and sells them at $6 each. How much was her profit?",
    options=("$12", "$10", "$5", "$30"),
    answer=1,
)


_BODY = '"label": "Exercise 1", "question": "Meron?", "options": ["$12", "$10"], "answer": 1'
_PRACTICE = "Have a go.\n\n```quiz\n{" + _BODY + ', "plain": true}\n```\n'
_LESSON = "### Lesson 1: Profit\n\n```quiz\n{" + _BODY + "}\n```\n"


_WORKED = "**Required**\n\nProfit\n\n**Answer**\n\n```answer\nverified: false\nP = $10\n```\n"
_EXPLAINED = "Glycolysis splits glucose in the cytoplasm."


@pytest.mark.parametrize(
    ("pick", "before", "last", "reworked"),
    [
        ("d", _WORKED, _PRACTICE, True),
        ("b", _WORKED, _PRACTICE, False),
        ("d", _WORKED, _LESSON, False),
        # A plain card under an explanation has no working to follow (review of #3043).
        ("d", _EXPLAINED, _PRACTICE, False),
    ],
)
def test_a_wrong_practice_answer_is_worked_as_before(
    pick: str, before: str, last: str, reworked: bool
) -> None:
    recent = [
        SimpleNamespace(role="assistant", content=before),
        SimpleNamespace(role="assistant", content=last),
    ]
    note = str(grading_note([AnsweredCard(_CARD, pick, Verdict(1))], "D", recent))
    assert (WORK_AS_BEFORE in note) is reworked
    assert ("No Given, Required or worked layout" in note) is not reworked


def test_only_the_answer_the_practice_followed_is_reworked() -> None:
    """ "solve 2x=8" worked, then "explain glycolysis", then a plain card on it: the card
    followed an explanation, not the working (review 2 of #3043)."""
    recent = [
        SimpleNamespace(role="assistant", content=_WORKED),
        SimpleNamespace(role="assistant", content=_EXPLAINED),
        SimpleNamespace(role="assistant", content=_PRACTICE),
    ]
    note = str(grading_note([AnsweredCard(_CARD, "d", Verdict(1))], "D", recent))
    assert WORK_AS_BEFORE not in note
    # Two practice problems after one worked answer: the second still follows that answer.
    recent = [
        SimpleNamespace(role="assistant", content=_WORKED),
        SimpleNamespace(role="assistant", content=_PRACTICE),
        SimpleNamespace(role="assistant", content=_PRACTICE),
    ]
    note = str(grading_note([AnsweredCard(_CARD, "d", Verdict(1))], "D", recent))
    assert WORK_AS_BEFORE in note


def test_a_pick_on_a_card_with_no_right_option_is_wrong() -> None:
    """The server found no option right: the keyed pick is wrong too (review of #3043)."""
    assert graded_wrong(AnsweredCard(_CARD, "b", Verdict(None)))
    assert graded_wrong(AnsweredCard(_CARD, "d", Verdict(1)))
    assert not graded_wrong(AnsweredCard(_CARD, "b", Verdict(1)))


def test_a_grading_turns_verdict_is_no_lead_to_cut() -> None:
    """ "Not quite — the right answer is $10, not $30." over the working stays (review of
    #3043): the worked_lead pass leaves a grading turn alone."""
    from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES

    reply = (
        "Not quite — the right answer is $10, not $30.\n\n**Required**\n\nProfit\n\n"
        "**Answer**\n\n```answer\nverified: false\nP = $10\n```\n"
    )
    lead = next(item for item in FINALIZE_PASSES if item.name == "worked_lead")
    ctx = SimpleNamespace(grading=True, worked=None, user_message_content="D")
    assert lead.run(cast("FinalizeState", SimpleNamespace(text=reply, ctx=ctx))) == reply
