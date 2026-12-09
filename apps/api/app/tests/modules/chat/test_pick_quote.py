"""The learner's pick quoted as they gave it in a graded reply's verdict (``pick_quote``).

The live chat (2026-12-09): "B" to a lesson card whose B was (2x + 6)(x - 3) came back "Not
quite. $2(x + 2)(x - 3)$ is wrong", an answer the card never offered.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import cast

from app.modules.chat.card_grading import AnsweredCard, grading_note, named_option, wrong_pick
from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES, FinalizeState
from app.modules.chat.pick_quote import quote_the_pick_pass, quoted_as_given
from app.modules.chat.quiz_cards import PracticeCard
from app.modules.chat.quiz_values import Verdict

_OPTIONS = ["2(x + 3)(x - 3)", "(2x + 6)(x - 3)", "2(x - 3)²", "2(x² - 9)"]
_QUESTION = "What is the fully factored form of 2x² - 18?"
_CARD = PracticeCard("Exercise 4", _QUESTION, tuple(_OPTIONS), 0)
_LIVE = (
    "Not quite. $2(x + 2)(x - 3)$ is wrong as a factoring of the expression, so let me show "
    "the right working.\n\nThe terms share a factor of $2$, so $x - 3$ is wrong to leave alone."
)


def _quoted(text: str, picked: str = "(2x + 6)(x - 3)") -> str:
    return quoted_as_given(text, picked, _OPTIONS, [_QUESTION])


def test_a_misquoted_pick_becomes_the_option_given() -> None:
    assert _quoted(_LIVE) == _LIVE.replace("2(x + 2)(x - 3)", "(2x + 6)(x - 3)")


def test_only_the_opening_paragraph_is_read() -> None:
    assert _quoted(_LIVE).endswith("so $x - 3$ is wrong to leave alone.")


def test_what_the_learner_said_they_picked_is_read_too() -> None:
    assert _quoted("Not quite, you picked $2(x - 2)^{2}$.", "2(x - 3)²") == (
        "Not quite, you picked $2(x - 3)^{2}$."
    )
    assert _quoted("So close: your answer, **Mitochondrion**, isn't right.", "Ribosome") == (
        "So close: your answer, **Ribosome**, isn't right."
    )


def test_what_it_calls_right_and_verdict_words_stay_as_written() -> None:
    # Review of #2964: the wrong pick is never what a reply calls right, and a verdict word in
    # bold is no answer.
    for text in (
        "Not quite. $x^{2} - 9$ is right as the inner factor.",
        "Not quite. $x = 3$ is correct.",
        "Not quite: your answer was **wrong**, but close.",
        "Not quite. As you said, **factoring out** the 2 comes first.",
        # Review 2 of #2964: part of the pick, and bold prose, are the reply's own.
        "Not quite. $x - 3$ is right, but $2x + 6$ is wrong to leave as it is.",
        "Not quite: your answer was **not quite right**, since 2 is still shared.",
        "Not quite: your pick **still has a common factor** of 2.",
        "Not quite. **This step** is wrong.",
    ):
        assert _quoted(text) == text


def test_an_option_with_units_or_money_is_set_in_bold() -> None:
    assert _quoted("Not quite, you picked $5.81$.", "5.18 m/s²") == (
        "Not quite, you picked **5.18 m/s²**."
    )
    assert _quoted("Not quite, you picked $8.02$.", "$8.20") == "Not quite, you picked **\\$8.20**."


def test_an_option_in_any_notation_stays_as_written() -> None:
    for text in (
        "Not quite: $(2x+6)(x-3)$ is wrong.",
        "Not quite, you picked $2(x^{2} - 9)$, which stops a step short.",
        "Not quite. **2(x-3)^2** is wrong, and $2(x + 3)(x - 3)$ is right.",
    ):
        assert _quoted(text) == text


def test_a_letter_and_the_question_stay_as_written() -> None:
    for text in ("Correct! **B** is right.", "Not quite. $2x^{2} - 18$ isn't right as it is."):
        assert _quoted(text) == text


def test_the_note_names_the_one_pick_it_grades_wrong() -> None:
    def picked(answered: list[AnsweredCard]) -> str | None:
        note = grading_note(answered, "B")
        return wrong_pick([{"role": "system", "content": str(note)}])

    given = picked([AnsweredCard(_CARD, "b", Verdict(0))])
    assert given == "B ((2x + 6)(x - 3))"
    assert named_option(given, _OPTIONS) == "(2x + 6)(x - 3)"
    # Right, none of the options, or one of two answers graded (review of #2964): no pick.
    assert picked([AnsweredCard(_CARD, "a", Verdict(0))]) is None
    assert picked([AnsweredCard(_CARD, "other", Verdict(0))]) is None
    other = PracticeCard("Exercise 5", "Find a.", ("5.35 m/s²", "4.78 m/s²"), 0)
    two = [AnsweredCard(_CARD, "b", Verdict(0)), AnsweredCard(other, "other", Verdict(0))]
    assert picked(two) is None
    # A second card none of whose options is right: its line names no answer, still a verdict.
    assert (
        picked([AnsweredCard(_CARD, "b", Verdict(0)), AnsweredCard(other, "a", Verdict(None))])
        is None
    )


def _state(text: str, *, answers: int = 1, server_text: bool = False) -> FinalizeState:
    card = json.dumps(
        {"label": "Exercise 4", "question": _QUESTION, "options": _OPTIONS, "answer": 0}
    )
    reply = SimpleNamespace(role="assistant", content=f"Your turn\n\n```quiz\n{card}\n```")
    note = grading_note([AnsweredCard(_CARD, "b", Verdict(0))] * answers, "B")
    ctx = SimpleNamespace(
        prompt_messages=[
            {"role": "system", "content": str(note)},
            {"role": "user", "content": "B"},
        ],
        recent_messages=[SimpleNamespace(role="user", content="teach me"), reply],
        regenerate_backup=None,
    )
    return cast(FinalizeState, SimpleNamespace(text=text, ctx=ctx, server_text=server_text))


def test_the_pass_quotes_the_pick_the_note_names() -> None:
    assert quote_the_pick_pass(_state(_LIVE)) == _quoted(_LIVE)


def test_the_pass_leaves_server_text_and_several_picks() -> None:
    assert quote_the_pick_pass(_state(_LIVE, server_text=True)) == _LIVE
    assert quote_the_pick_pass(_state(_LIVE, answers=2)) == _LIVE


def test_the_pass_is_a_finalize_pass() -> None:
    assert "quoted_pick" in [one.name for one in FINALIZE_PASSES]
