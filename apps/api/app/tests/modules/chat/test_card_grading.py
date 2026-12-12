"""An answer to a practice card graded against the server's solve, a key it cannot confirm
only as the card's claim (``card_grading``).

The cards and messages are the STEM chat's (2026-12-03/04): "for the exercise i get 5.18 m/s²,
9.81 x 0.5279. thats not one of the options" (p-a#33) was told the card's 5.35 was right, and
the reply wrote "I must follow this instruction"; "i got 3" for a remainder keyed 7 was marked
wrong (m-a#42).
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chat import card_grading
from app.modules.chat.card_grading import AnsweredCard, answered_cards, verdict_line
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.prompt_constants.lesson_flow import lesson_judge_contract
from app.modules.chat.prompt_constants.practice import (
    KEY_STANDS,
    RIGHT_ANSWER_WORDS,
    quiz_verdict_note,
)
from app.modules.chat.quiz_cards import PracticeCard
from app.modules.chat.quiz_values import Verdict
from app.modules.chat.turn_trace import begin_turn_trace
from app.tests.fakes import isolated_settings
from app.tests.modules.chat.test_decided_turn import _card_read, _turn

_SETTINGS = isolated_settings()

# m-a#41: P(2) is 3, keyed 7.
_REMAINDER = PracticeCard(
    "Exercise 1",
    "Find the remainder when $x^3 - 4x^2 + 2x + 7$ is divided by $x - 2$.",
    ("$7$", "$3$", "$15$", "$11$"),
    0,
)
# p-a#32: 5.18 is right, keyed 5.35; no solver reads it (no mass).
_SLOPE = PracticeCard(
    "Exercise 1",
    "A block slides down a 40° slope with μk = 0.15. Find its acceleration.",
    ("5.35 m/s²", "4.78 m/s²", "5.89 m/s²", "6.02 m/s²"),
    0,
)
# p-b#2: the server confirms 340 m/s.
_SOUND = PracticeCard(
    "Exercise 1",
    "A sound wave in air has a frequency of 425 Hz and a wavelength of 0.80 m. What is its speed?",
    ("425 m/s", "340 m/s", "272 m/s", "531 m/s"),
    1,
)


@pytest.mark.asyncio
async def test_the_server_solves_each_answered_card() -> None:
    found = await answered_cards([(_REMAINDER, "b"), (_SOUND, "b")], _SETTINGS)
    assert [item.server for item in found] == [Verdict(1), Verdict(1)]
    assert found[0].keyed.answer == 1 and not found[0].checked
    assert found[1].checked and found[1].keyed is _SOUND


def test_a_right_answer_to_a_wrong_key_is_graded_right() -> None:
    line = verdict_line(AnsweredCard(_REMAINDER, "b", Verdict(1)))
    assert line == (
        "Exercise 1: the answer given, B ($3$), is right. The card's answer, A ($7$), is wrong."
    )
    wrong = verdict_line(AnsweredCard(_REMAINDER, "a", Verdict(1)))
    assert wrong == (
        "Exercise 1: the answer given, A ($7$), is wrong; the right answer is B ($3$). The "
        "card's answer, A ($7$), is wrong."
    )


def test_an_unconfirmed_key_is_context_not_a_verdict() -> None:
    line = str(verdict_line(AnsweredCard(_SLOPE, "other", None)))
    assert line == (
        "Exercise 1: the answer given is none of the options; the card's answer as written is A "
        "(5.35 m/s²), and the app has not worked this question out."
    )
    assert "the right answer is" not in line
    note = quiz_verdict_note([line], checked=False)
    assert "as the app checked it" not in note and "that verdict" not in note
    assert KEY_STANDS in note


def test_a_card_no_option_of_is_right_says_so() -> None:
    line = verdict_line(AnsweredCard(_SLOPE, "a", Verdict(None)))
    assert line == (
        "Exercise 1: the app worked this question out and none of the card's options is "
        "right, so the card's answer, A (5.35 m/s²), is wrong; work the question out from its own "
        "numbers and grade the answer against that value."
    )


def test_a_checked_note_reads_as_before() -> None:
    line = verdict_line(AnsweredCard(_SOUND, "b", Verdict(1)))
    assert line == "Exercise 1: the answer given, B (340 m/s), is right."
    assert quiz_verdict_note([line]).startswith(
        "Grade this message's answer to the practice card in your last reply as the app "
        "checked it:\n- Exercise 1: the answer given, B (340 m/s), is right.\n"
    )


def _after(card: PracticeCard) -> list[Any]:
    body = {
        "label": card.label,
        "question": card.question,
        "options": list(card.options),
        "answer": card.answer,
    }
    reply = f"Here's one to try.\n\n```quiz\n{json.dumps(body, ensure_ascii=False)}\n```"
    return [SimpleNamespace(role="assistant", content=reply)]


def _note(ctx: Any) -> str:
    return str(ctx.prompt_messages[-2]["content"])


async def _no_word(cards: list[Any], _settings: Any) -> list[None]:
    return [None for _ in cards]


@pytest.mark.parametrize(
    "message",
    [
        "for the exercise i get 5.18 m/s², 9.81 x 0.5279. thats not one of the options",
        # The same answer in Spanish: the note's words are the app's, in any language.
        "en el ejercicio me sale 5.18 m/s², 9.81 x 0.5279. no está entre las opciones",
    ],
)
@pytest.mark.asyncio
async def test_p_a_33_is_graded_on_its_merits(
    monkeypatch: pytest.MonkeyPatch, message: str
) -> None:
    monkeypatch.setattr(card_grading, "server_verdicts", _no_word)
    trace = begin_turn_trace("new")
    ctx = _turn(message, _card_read(["other"], follow="answer"), recent_messages=_after(_SLOPE))
    await decide_from_the_read(ctx, _SETTINGS)
    note = _note(ctx)
    assert "the right answer is 5.35" not in note
    assert "as the app checked it" not in note
    assert "the card's answer as written is A (5.35 m/s²)" in note
    assert "read.quiz_answer" in trace.prompt_rules


@pytest.mark.asyncio
async def test_m_a_42_is_graded_against_the_server() -> None:
    ctx = _turn("i got 3", _card_read(["b"], follow="answer"), recent_messages=_after(_REMAINDER))
    await decide_from_the_read(ctx, _SETTINGS)
    note = _note(ctx)
    assert "the answer given, B ($3$), is right. The card's answer, A ($7$), is wrong." in note


def _lesson(card: PracticeCard) -> list[Any]:
    body: dict[str, Any] = {
        "label": card.label,
        "question": card.question,
        "options": list(card.options),
    }
    body["answer"] = card.answer
    reply = (
        "### Lesson 2: Friction on a slope\n\nFriction opposes the slide.\n\n### Your turn\n\n"
        f"```quiz\n{json.dumps(body, ensure_ascii=False)}\n```"
    )
    return [SimpleNamespace(role="assistant", content=reply)]


@pytest.mark.asyncio
async def test_a_lesson_card_with_an_unchecked_key_is_judged_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The pick 4.78 against a key of 5.35 the app never worked out: no "wrong, try again" on
    # the key alone; the card's note grades it, and the reply's own working may overrule the
    # key (review of #2783 and #2903).
    monkeypatch.setattr(card_grading, "server_verdicts", _no_word)
    trace = begin_turn_trace("new")
    ctx = _turn("4.78", _card_read(["b"], follow="answer"), recent_messages=_lesson(_SLOPE))
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.lesson_judge" in trace.prompt_rules
    assert "read.lesson_retry" not in trace.prompt_rules
    contract = lesson_judge_contract(2, unchecked=True)
    assert any(message["content"] == contract for message in ctx.prompt_messages)


@pytest.mark.asyncio
async def test_a_lesson_card_the_server_keyed_again_retries_a_wrong_pick() -> None:
    # m-a#41's card in a lesson, keyed 7; the server's remainder is 3. "7" is wrong.
    trace = begin_turn_trace("new")
    ctx = _turn("7", _card_read(["a"], follow="answer"), recent_messages=_lesson(_REMAINDER))
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.lesson_retry" in trace.prompt_rules


@pytest.mark.asyncio
async def test_a_card_standing_on_its_own_arithmetic_is_graded_on_its_merits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two readings: the finalize pass kept the card on its working, so grading never stamps
    # the server's other option over it.
    card = PracticeCard(
        "Exercise 1",
        "A sound wave has a frequency of 425 Hz and a wavelength of 0.80 m. Its speed?",
        ("425 m/s", "340 m/s", "272 m/s", "531 m/s"),
        1,
        explanation="$v = f\\lambda = 425 \\times 0.80 = 340$ m/s",
    )

    async def disagrees(cards: list[Any], _settings: Any) -> list[Verdict]:
        return [Verdict(0) for _ in cards]

    monkeypatch.setattr(card_grading, "server_verdicts", disagrees)
    [item] = await answered_cards([(card, "b")], _SETTINGS)
    assert item.server is None and item.keyed is card


@pytest.mark.asyncio
async def test_a_lesson_card_no_option_of_is_right_is_judged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Review of #2783: Verdict(None) at grading names no right option, so "5.35" (the card's
    # key) gets no "Correct!" and the next lesson beside a line saying the key is wrong.
    async def none_right(cards: list[Any], _settings: Any) -> list[Verdict]:
        return [Verdict(None) for _ in cards]

    monkeypatch.setattr(card_grading, "server_verdicts", none_right)
    trace = begin_turn_trace("new")
    ctx = _turn("5.35", _card_read(["a"], follow="answer"), recent_messages=_lesson(_SLOPE))
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.lesson_judge" in trace.prompt_rules
    assert "read.lesson_next" not in trace.prompt_rules


def test_the_judge_contract_says_nothing_of_the_apps_solve() -> None:
    # Review of #2795: beside a verdict line saying the app worked the card out, the contract
    # never says it did not.
    assert "the app" not in lesson_judge_contract(2, unchecked=True)


# Live chat, 2026-12-09: the learner's right "B" was graded "Not quite", the reply reasoning
# that acetyl-CoA enters the cycle; no solver reads a biology card.
_GLYCOLYSIS = PracticeCard(
    "Question 3",
    "What is the end product of glycolysis that enters the Krebs cycle after further steps?",
    ("Acetyl-CoA", "Pyruvate", "Lactate", "Oxaloacetate"),
    1,
)


@pytest.mark.asyncio
async def test_a_card_with_nothing_to_work_out_is_graded_by_its_key() -> None:
    answered = [(_GLYCOLYSIS, "b"), (_GLYCOLYSIS, "a")]
    found = await answered_cards(answered, _SETTINGS, subject="everyday")
    assert [item.server for item in found] == [Verdict(1), Verdict(1)]
    assert verdict_line(found[0]) == "Question 3: the answer given, B (Pyruvate), is right."
    assert verdict_line(found[1]) == (
        "Question 3: the answer given, A (Acetyl-CoA), is wrong; the right answer is B (Pyruvate)."
    )
    note = str(card_grading.grading_note(found[:1], "B"))
    assert KEY_STANDS not in note
    # With the server's checks off too: nothing to work out needs no solver.
    unchecked = _SETTINGS.model_copy(update={"quiz_check_enabled": False})
    off = await answered_cards(answered, unchecked, subject="everyday")
    assert [item.server for item in off] == [Verdict(1), Verdict(1)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("card", "subject"),
    [
        # Maths a reply may work keeps the key as the card's claim (review of #2965).
        (PracticeCard("Exercise 1", "Factor x² − y².", ("(x − y)²", "(x + y)(x − y)"), 0), "maths"),
        (
            PracticeCard("Exercise 1", "Factor x² − y².", ("(x − y)²", "(x + y)(x − y)"), 0),
            "everyday",
        ),
        (
            PracticeCard(
                "Exercise 1", "What is seven times eight?", ("fifty-four", "fifty-six"), 0
            ),
            "maths",
        ),
        (
            PracticeCard("Exercise 1", "When did the Berlin Wall fall?", ("1989", "1991"), 0),
            "everyday",
        ),
        # A read with no word, or a code card, keeps it too.
        (_GLYCOLYSIS, None),
        (
            PracticeCard("Exercise 1", "Which loop runs?", ("for", "while"), 0, code="x = y"),
            "everyday",
        ),
    ],
)
async def test_a_card_a_reply_may_work_keeps_the_key_as_its_claim(
    card: PracticeCard, subject: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(card_grading, "server_verdicts", _no_word)
    found = await answered_cards([(card, "b")], _SETTINGS, subject=subject)
    assert found[0].server is None


@pytest.mark.asyncio
async def test_a_words_lesson_card_answered_wrong_is_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Graded by its key, a wrong pick tries the lesson's idea again (review of #2965).
    monkeypatch.setattr(card_grading, "server_verdicts", _no_word)
    read = _card_read(["a"], follow="answer").model_copy(update={"subject": "everyday"})
    trace = begin_turn_trace("new")
    ctx = _turn("A", read, recent_messages=_lesson(_GLYCOLYSIS))
    await decide_from_the_read(ctx, _SETTINGS)
    assert "read.lesson_retry" in trace.prompt_rules


# Live chat, 2026-12-09: "D" to this card was told to fix signs it already had opposite.
_SQUARES = PracticeCard(
    "Exercise 1",
    "What is the fully factored form of 4x² - 49?",
    ("(2x + 7)(2x - 7)", "(2x + 7)(2x + 7)", "(2x - 7)²", "(4x + 7)(x - 7)"),
    0,
)


@pytest.mark.asyncio
async def test_a_wrong_pick_is_graded_with_what_it_works_out_to() -> None:
    (found,) = await answered_cards([(_SQUARES, "d")], _SETTINGS)
    assert found.server == Verdict(0)
    line = str(verdict_line(found))
    assert line.endswith(
        "Option D ((4x + 7)(x - 7)) multiplies out to $4 x^{2} - 21 x - 49$, not $4 x^{2} - 49$: "
        "name that as the fix."
    )
    # A bare "D" holds no working: the note keeps the option's fix, never a rule against it
    # (review 2 of #2969).
    note = str(card_grading.grading_note([found], "D"))
    assert card_grading.ANSWER_ALONE_OPTION in note
    assert card_grading.ANSWER_ALONE not in note
    # A right pick, and a card with no workings, say no slip.
    (right,) = await answered_cards([(_SQUARES, "a")], _SETTINGS)
    assert "slip" not in str(verdict_line(right))
    assert "slip" not in str(verdict_line(AnsweredCard(_REMAINDER, "a", Verdict(1))))


@pytest.mark.asyncio
async def test_a_working_that_fails_drops_only_the_slip(monkeypatch: pytest.MonkeyPatch) -> None:
    # Review of #2969: the workings are read on their own; one that fails or times out never
    # costs the card its verdict.
    from app.modules.chat import quiz_check

    def fails(*_: Any) -> tuple[str | None, ...]:
        raise TimeoutError

    monkeypatch.setattr(quiz_check, "option_workings_of", fails)
    (found,) = await answered_cards([(_SQUARES, "d")], _SETTINGS)
    assert found.server == Verdict(0)
    assert found.server is not None and found.server.worked == ()
    assert "slip" not in str(verdict_line(found))


@pytest.mark.asyncio
async def test_a_slow_working_is_never_waited_on(monkeypatch: pytest.MonkeyPatch) -> None:
    # Review 2 of #2969: read beside the key, a working still running when the key is in
    # says nothing, and the verdict comes in its time.
    import time

    from app.modules.chat import quiz_check

    def slow(*_: Any) -> tuple[str | None, ...]:
        time.sleep(4)
        return ("never seen",) * 4

    monkeypatch.setattr(quiz_check, "option_workings_of", slow)
    (found,) = await answered_cards([(_SQUARES, "d")], _SETTINGS)
    assert found.server == Verdict(0)
    assert found.server is not None and found.server.worked == ()


@pytest.mark.parametrize("checked", [True, False])
def test_both_grading_notes_say_the_right_answer_not_the_key(checked: bool) -> None:
    """ "The keyed answer '2.0 mol' is correct" (QA chat, 2026-12-11)."""
    assert RIGHT_ANSWER_WORDS in quiz_verdict_note(["Exercise 1: B is right."], checked=checked)
