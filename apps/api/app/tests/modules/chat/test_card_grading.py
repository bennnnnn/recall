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
from app.modules.chat.prompt_constants.practice import quiz_verdict_note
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
    assert line == ("Exercise 1: the answer given, $3$, is right. The card's key, $7$, is wrong.")
    wrong = verdict_line(AnsweredCard(_REMAINDER, "a", Verdict(1)))
    assert wrong == (
        "Exercise 1: the answer given, $7$, is wrong; the right answer is $3$. The card's "
        "key, $7$, is wrong."
    )


def test_an_unconfirmed_key_is_the_cards_claim() -> None:
    line = verdict_line(AnsweredCard(_SLOPE, "other", None))
    assert line == (
        "Exercise 1: the answer given is none of the options; the card's key says "
        "5.35 m/s², unchecked."
    )
    assert "the right answer is" not in str(line)
    note = quiz_verdict_note([str(line)], checked=False)
    assert "as the app checked it" not in note
    assert "work the question out from its own numbers first" in note
    assert "right whatever the key says" in note


def test_a_card_no_option_of_is_right_says_so() -> None:
    line = verdict_line(AnsweredCard(_SLOPE, "a", Verdict(None)))
    assert line == (
        "Exercise 1: the app worked this question out and none of the card's options is "
        "right, so the card's key, 5.35 m/s², is wrong."
    )


def test_a_checked_note_reads_as_before() -> None:
    line = verdict_line(AnsweredCard(_SOUND, "b", Verdict(1)))
    assert line == "Exercise 1: the answer given, 340 m/s, is right."
    assert quiz_verdict_note([line]).startswith(
        "Grade this message's answer to the practice card in your last reply as the app "
        "checked it:\n- Exercise 1: the answer given, 340 m/s, is right.\n"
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


@pytest.mark.asyncio
async def test_p_a_33_is_graded_on_its_merits(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_word(cards: list[Any], _settings: Any) -> list[None]:
        return [None for _ in cards]

    monkeypatch.setattr(card_grading, "server_verdicts", no_word)
    trace = begin_turn_trace("new")
    message = "for the exercise i get 5.18 m/s², 9.81 x 0.5279. thats not one of the options"
    ctx = _turn(message, _card_read(["other"], follow="answer"), recent_messages=_after(_SLOPE))
    await decide_from_the_read(ctx, _SETTINGS)
    note = _note(ctx)
    assert "the right answer is 5.35" not in note
    assert "as the app checked it" not in note
    assert "the card's key says 5.35 m/s², unchecked" in note
    assert "read.quiz_answer" in trace.prompt_rules


@pytest.mark.asyncio
async def test_m_a_42_is_graded_against_the_server() -> None:
    ctx = _turn("i got 3", _card_read(["b"], follow="answer"), recent_messages=_after(_REMAINDER))
    await decide_from_the_read(ctx, _SETTINGS)
    note = _note(ctx)
    assert "the answer given, $3$, is right. The card's key, $7$, is wrong." in note
