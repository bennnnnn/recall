"""A learner's answer graded on the facts: the server's key when it has one, whether the answer
is the card's keyed option when it has none, and no slip the learner did not make.

The cards and messages are the round-2 live chat's (2026-12-05): "D. easy bro its the same as
iron lol" (right) graded "Not quite — … so option D is correct" (kebede#21); "C" (wrong)
graded "Correct … the card's key was wrong, not you … hold on … Your pick was wrong"
(kebede#141); "D obviously, mass cancels" graded "Option 3 … is right" (kebede#36); "278.5"
after two cards of one question asked "¿ejercicio 1 o 2?" (sofia#53).
"""

from __future__ import annotations

import json
import re
from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chat import card_grading
from app.modules.chat.card_grading import (
    AnsweredCard,
    answered_cards,
    asks_which,
    grading_note,
    verdict_line,
)
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.prompt_constants.conversation import CHECK_BEFORE_VERDICT, FOLLOW_NOTES
from app.modules.chat.prompt_constants.practice import (
    APP_LINES_STAND,
    KEY_STANDS,
    MISS_TAKES_NO_EMOJI,
    NAMED_OPTION,
    THEIR_SLIPS_ONLY,
    quiz_verdict_note,
)
from app.modules.chat.prompt_constants.worked import CHECKED_ANSWER_RECORDS, THEIR_ANSWER_NOTE
from app.modules.chat.quiz_cards import PracticeCard
from app.modules.chat.quiz_check import server_verdicts
from app.modules.chat.quiz_values import Verdict
from app.modules.chat.turn_trace import begin_turn_trace
from app.tests.fakes import isolated_settings
from app.tests.modules.chat.test_decided_turn import _card_read, _turn

# A verdict here is worked in the SymPy pool within the grading's wait; on a loaded CI runner
# 2 s ran out and "differentiates to …" was left off a line (#3112's run). The tests judge
# what a verdict says, not how fast it comes, so they wait as long as a solve may take.
_SETTINGS = isolated_settings().model_copy(update={"quiz_check_wait_seconds": 60.0})


@pytest.fixture(autouse=True)
def _patient_grading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.modules.chat.card_grading._WAIT_SECONDS", 60.0)


# kebede#20: keyed D, right.
_ALUMINIUM = PracticeCard(
    "Exercise 1",
    "Balance the chemical equation: Al + O₂ → Al₂O₃. What are the coefficients from left to right?",
    ("3, 2, 4", "2, 2, 2", "1, 1, 1", "4, 3, 2"),
    3,
)
# kebede#140: keyed B, right; the learner picked C.
_PARTS = PracticeCard(
    "Exercise 1",
    "Evaluate $\\int x \\cos x \\, dx$",
    (
        "$-x \\sin x + \\cos x + C$",
        "$x \\sin x + \\cos x + C$",
        "$x \\sin x - \\cos x + C$",
        "$x \\cos x - \\sin x + C$",
    ),
    1,
)
# kebede#35: keyed D, right.
_SLOPE = PracticeCard(
    "Exercise 3",
    "A 4 kg block slides down a frictionless slope at 30°, with g = 10 m/s². What is its "
    "acceleration down the slope?",
    ("20 m/s²", "2.5 m/s²", "10 m/s²", "5 m/s²"),
    3,
)


def _as_dict(card: PracticeCard) -> dict[str, Any]:
    return {"question": card.question, "options": list(card.options), "answer": card.answer}


@pytest.mark.asyncio
async def test_the_app_solves_cards_whose_options_are_no_values() -> None:
    # An antiderivative's options and a balance's coefficients: SymPy and the balancer have
    # the answer; the comparison of values could not name the option.
    found = await server_verdicts([_as_dict(_PARTS), _as_dict(_ALUMINIUM)], _SETTINGS)
    assert found == [Verdict(1), Verdict(3)]


@pytest.mark.asyncio
async def test_a_factoring_card_is_held_to_the_same_factors() -> None:
    # The live chat's card (2026-12-08): SymPy's (x + 1)(2x + 3) is its (2x + 3)(x + 1).
    card = {
        "question": "What is the factored form of 2x² + 5x + 3?",
        "options": ["(2x + 1)(x + 3)", "(2x + 3)(x + 3)", "(x + 3)(x + 1)", "(2x + 3)(x + 1)"],
        "answer": 3,
    }
    assert await server_verdicts([card], _SETTINGS) == [Verdict(3)]


@pytest.mark.asyncio
async def test_a_factoring_card_with_two_right_options_cannot_stand() -> None:
    # Live chat, 2026-12-09: the same factors in two orders, A and C.
    card = {
        "question": "What is the factored form of 6x² - 7x + 2?",
        "options": ["(2x - 1)(3x - 2)", "(3x - 1)(2x - 2)", "(3x - 2)(2x - 1)", "(6x - 1)(x - 2)"],
        "answer": 2,
    }
    # Held, the card goes; an answer to one already shown is graded on no server verdict,
    # never against "none of the options is right" (review of #2962).
    assert await server_verdicts([card], _SETTINGS, confirm_keys=True) == [Verdict(None)]
    assert await server_verdicts([card], _SETTINGS) == [None]


@pytest.mark.asyncio
async def test_kebede_141_is_graded_wrong_against_the_apps_key() -> None:
    [item] = await answered_cards([(_PARTS, "c")], _SETTINGS)
    assert item.checked
    assert verdict_line(item) == (
        "Exercise 1: the answer given, C ($x \\sin x - \\cos x + C$), is wrong; the right "
        "answer is B ($x \\sin x + \\cos x + C$). Option C ($x \\sin x - \\cos x + C$) "
        "differentiates to $x \\cos {x} + 2 \\sin {x}$, not $x \\cos {x}$: name that as the fix."
    )


def test_kebede_36_names_the_pick_by_its_letter_and_words() -> None:
    line = verdict_line(AnsweredCard(_SLOPE, "d", Verdict(3)))
    assert line == "Exercise 3: the answer given, D (5 m/s²), is right."
    note = quiz_verdict_note([str(line)])
    assert NAMED_OPTION in note


def test_a_letter_past_f_or_an_option_of_letters_is_no_name() -> None:
    blood = PracticeCard("Mixed 1", "Universal recipient?", ("O", "AB", "A", "B"), 1)
    assert verdict_line(AnsweredCard(blood, "b", Verdict(1))) == (
        "Mixed 1: the answer given, AB, is right."
    )
    many = PracticeCard("Exercise 1", "Pick seven.", tuple(str(n) for n in range(1, 8)), 6)
    assert verdict_line(AnsweredCard(many, "g", Verdict(6))) == (
        "Exercise 1: the answer given, 7, is right."
    )


def test_kebede_21_says_the_pick_is_the_keyed_option() -> None:
    # The app has no word: the line says the learner's D is the option the card was keyed
    # to, and the note that such an answer is right unless the working reaches another.
    line = str(verdict_line(AnsweredCard(_ALUMINIUM, "d", None)))
    assert line == (
        "Exercise 1: the answer given, D (4, 3, 2), is the card's answer as written; the app "
        "has not worked this question out."
    )
    note = quiz_verdict_note([line], checked=False)
    assert KEY_STANDS in note
    assert KEY_STANDS not in quiz_verdict_note([line], checked=True)


def test_an_unchecked_wrong_pick_names_the_key_it_is_not() -> None:
    line = verdict_line(AnsweredCard(_PARTS, "c", None))
    assert line == (
        "Exercise 1: the answer given, C ($x \\sin x - \\cos x + C$), is not the card's answer "
        "as written, B ($x \\sin x + \\cos x + C$); the app has not worked this question out."
    )


def test_no_slip_the_learner_did_not_make() -> None:
    # kebede#9's squaring, kebede#137's product rule, jordan#71's "you kept the sign
    # straight" after "b?", sofia#51's "306 leaves out the urea term": each note that judges
    # a learner's answer says a slip must be in what they wrote.
    assert THEIR_SLIPS_ONLY in quiz_verdict_note(["x"], checked=True)
    assert THEIR_SLIPS_ONLY in quiz_verdict_note(["x"], checked=False)
    assert THEIR_SLIPS_ONLY in CHECK_BEFORE_VERDICT
    # The worked contract's check of their answer: the note beside every calculation laid
    # out says it (``their_answer``, 2026-12-06).
    assert THEIR_SLIPS_ONLY in THEIR_ANSWER_NOTE
    assert THEIR_SLIPS_ONLY not in CHECKED_ANSWER_RECORDS


@pytest.mark.parametrize("checked", [True, False])
def test_a_wrong_verdict_takes_no_emoji(checked: bool) -> None:
    """A wrong Spanish verb was opened "Not quite 🎉" (lesson QA, 2026-12-14): the note's
    example put 🎉 beside both verdicts. Only a right answer's may celebrate, on either note."""
    note = quiz_verdict_note(
        ["Exercise 1: the answer given, A (trabajo), is wrong."], checked=checked
    )
    assert MISS_TAKES_NO_EMOJI in note
    # Every emoji in an example is tied to the right answer in words: the old example,
    # ("Correct! 🎉", or "Not quite" and the one fix), offered it for either verdict.
    emoji = re.compile("[\U0001f300-\U0001faff\u2600-\u27bf]")
    for found in emoji.finditer(note):
        example = note[: found.start()].rsplit('"', 2)[-1] + note[found.start() :]
        assert example.startswith("Correct! ") and note[found.end() :].startswith(
            '" for a right answer'
        ), note[max(0, found.start() - 40) : found.end() + 40]


def test_jordan_135_an_explain_follow_up_checks_their_working_first() -> None:
    # "wait if u = x then dv is ln(x) dx so v should be x ln x - x right?" was read as asking
    # what the last reply meant, and answered "No" though it was right.
    assert FOLLOW_NOTES["explain"].endswith(CHECK_BEFORE_VERDICT)


def _two_of_one_question() -> list[Any]:
    # sofia#52: the same patient twice, one card keyed 283 (278.5 is right), one 278.5.
    question = (
        "A patient in the emergency department has Na⁺ 132 mmol/L, glucose 126 mg/dL and BUN "
        "21 mg/dL. Calculate the plasma osmolality in mOsm/kg."
    )
    first = {
        "label": "Exercise 1",
        "question": question,
        "options": ["107 mOsm/kg", "274 mOsm/kg", "283 mOsm/kg", "288 mOsm/kg"],
        "answer": 2,
    }
    second = {
        "label": "Exercise 2",
        "question": question,
        "options": ["139.5 mOsm/kg", "271.5 mOsm/kg", "288.5 mOsm/kg", "278.5 mOsm/kg"],
        "answer": 3,
    }
    reply = "\n\n".join(
        f"```quiz\n{json.dumps(card, ensure_ascii=False)}\n```" for card in (first, second)
    )
    return [SimpleNamespace(role="assistant", content=f"Here is one to try.\n\n{reply}")]


async def _no_word(cards: list[Any], _settings: Any) -> list[None]:
    return [None for _ in cards]


@pytest.mark.asyncio
async def test_sofia_53_one_answer_to_two_cards_of_one_question_is_graded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(card_grading, "server_verdicts", _no_word)
    trace = begin_turn_trace("new")
    message = "278.5. pero por qué hay dos preguntas iguales y en una pone 283?"
    read = _card_read(["other", "d"], unplaced=True)
    ctx = _turn(message, read, recent_messages=_two_of_one_question())
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.quiz_which" not in trace.prompt_rules
    assert "read.quiz_answer" in trace.prompt_rules
    note = str(ctx.prompt_messages[-2]["content"])
    assert (
        "Exercise 1: the answer given is none of the options; the card's answer as written is "
        "C (283 " in note
    )
    assert "the answer given, D (278.5 mOsm/kg), is the card's answer as written" in note


@pytest.mark.asyncio
async def test_a_letter_on_two_cards_of_one_question_is_asked_about(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # "B" is 274 on one card and 271.5 on the other: which it means is asked (review of #2877).
    monkeypatch.setattr(card_grading, "server_verdicts", _no_word)
    trace = begin_turn_trace("new")
    read = _card_read(["b", "b"], unplaced=True)
    ctx = _turn("B", read, recent_messages=_two_of_one_question())
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.quiz_which" in trace.prompt_rules
    assert "read.quiz_answer" not in trace.prompt_rules


def test_one_value_both_cards_list_is_one_answer() -> None:
    # sofia#52's duplicate cards: "278.5" read as B on one and C on the other names one value.
    first = PracticeCard("Exercise 1", "Osmolality?", ("274", "278.5", "283"), 1)
    second = PracticeCard("Exercise 2", "Osmolality?", ("271.5", "288.5", "278.5"), 2)
    assert not asks_which([AnsweredCard(first, "b"), AnsweredCard(second, "c")])
    assert asks_which([AnsweredCard(first, "b"), AnsweredCard(second, "b")])


def test_the_apps_line_stands_over_a_key_it_found_wrong() -> None:
    # m-a#42: the app worked the remainder out as 3; the card was keyed 7, the learner sent 7.
    card = PracticeCard("Exercise 1", "Remainder?", ("$7$", "$3$"), 0)
    note = str(grading_note([AnsweredCard(card, "a", Verdict(1))]))
    assert "the answer given, A ($7$), is wrong; the right answer is B ($3$)" in note
    assert note.startswith("Grade this message's answer") and KEY_STANDS not in note
    # Beside a card the app has not worked out, its line still stands (review of #2877).
    other = PracticeCard("Exercise 2", "Osmolality?", ("274", "278.5"), 1)
    mixed = str(grading_note([AnsweredCard(card, "a", Verdict(1)), AnsweredCard(other, "b")]))
    assert APP_LINES_STAND in mixed and KEY_STANDS in mixed
    alone = str(grading_note([AnsweredCard(other, "b")]))
    assert APP_LINES_STAND not in alone and KEY_STANDS in alone


@pytest.mark.asyncio
async def test_a_question_asking_for_the_wrong_option_is_never_keyed() -> None:
    # The option that is the answer is the one such a card does not want (review of #2877).
    negated = {
        "question": "Which of these is NOT an antiderivative of $2x$?",
        "options": ["$x^2 + C$", "$x + C$", "$2x^2 + C$"],
        "answer": 1,
    }
    aluminium = {
        **_as_dict(_ALUMINIUM),
        "question": "Balance Al + O2 -> Al2O3. Which set of coefficients, left to right, is "
        "NOT correct?",
    }
    assert await server_verdicts([negated, aluminium], _SETTINGS) == [None, None]
