"""A practice turn's card shows as a plain question; every other card stays the lesson's."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.modules.chat.practice_question import plain_questions, practice_question
from app.modules.chat.quiz_cards import practice_cards
from app.modules.chat.quiz_hold import LEFT_OUT

_CARD = {
    "label": "Exercise 1",
    "question": "A 20 kg crate slides at 5.0 m/s up a frictionless hill. How high does it go?",
    "options": ["0.64 m", "5.10 m", "1.27 m", "2.55 m"],
    "answer": 2,
    "explanation": "h = v^2 / 2g = 25 / 19.62 = 1.27 m",
}
_REPLY = f"Take your time with this one.\n\n```quiz\n{json.dumps(_CARD)}\n```\n"


def _cards(text: str) -> list[dict[str, object]]:
    bodies = text.split("```quiz\n")[1:]
    return [json.loads(body.split("\n```")[0]) for body in bodies]


def test_a_practice_turns_cards_are_plain() -> None:
    state = SimpleNamespace(text=_REPLY, ctx=SimpleNamespace(practising=True))

    (card,) = _cards(practice_question(state))  # type: ignore[arg-type]

    assert card == {**_CARD, "plain": True}
    # The model's own lead line stays as it wrote it, above the card.
    assert practice_question(state).startswith("Take your time with this one.\n\n```quiz\n")  # type: ignore[arg-type]


def test_a_card_in_a_run_of_practice_is_a_plain_question() -> None:
    """The owner (2026-12-13): "Do it" after three practice problems, its turn read as no
    practice, got "Exercise 4" with Check answer; that card is for quizzes only."""
    last = f"Have a go.\n\n```quiz\n{json.dumps({**_CARD, 'plain': True})}\n```\n"
    state = SimpleNamespace(
        text=_REPLY,
        ctx=SimpleNamespace(
            practising=False,
            user_message_content="Do it",
            recent_messages=[SimpleNamespace(role="assistant", content=last)],
        ),
    )

    (card,) = _cards(practice_question(state))  # type: ignore[arg-type]

    assert card == {**_CARD, "plain": True}


@pytest.mark.parametrize(
    ("text", "asked"),
    [
        # A lesson's card (its title), which copied the mark from a practice card earlier in
        # the chat (live chat, 2026-12-07): the mark is the server's.
        (
            f"### Lesson 1: Heights\n\n```quiz\n{json.dumps({**_CARD, 'plain': True})}\n```\n",
            "next",
        ),
        # A quiz the message asks for, in any words or language (review 2 of #3043).
        (_REPLY, "quiz me on projectile motion"),
        (_REPLY, "Can I get a quiz on the French Revolution?"),
        (_REPLY, "test my knowledge of cell biology"),
        (_REPLY, "Hazme un quiz sobre capitales"),
    ],
)
def test_a_lessons_or_an_asked_quizs_card_keeps_check_answer(text: str, asked: str) -> None:
    state = SimpleNamespace(
        text=text, ctx=SimpleNamespace(practising=False, user_message_content=asked)
    )

    (card,) = _cards(practice_question(state))  # type: ignore[arg-type]

    assert card == _CARD


@pytest.mark.parametrize(
    ("last", "checked"),
    [
        # An asked quiz still going: "yes" to "Want another round?" (review of #3043).
        (f"```quiz\n{json.dumps(_CARD)}\n```\n\nWant another round?", True),
        # Practice problems set before: the next card is a problem posed, plain.
        (f"```quiz\n{json.dumps({**_CARD, 'plain': True})}\n```\n", False),
    ],
)
def test_a_quiz_still_going_keeps_check_answer(last: str, checked: bool) -> None:
    recent = [SimpleNamespace(role="assistant", content=last)]
    state = SimpleNamespace(
        text=_REPLY,
        ctx=SimpleNamespace(practising=False, user_message_content="yes", recent_messages=recent),
    )

    (card,) = _cards(practice_question(state))  # type: ignore[arg-type]

    assert card == (_CARD if checked else {**_CARD, "plain": True})


def test_the_mark_changes_nothing_the_server_reads() -> None:
    """Grading, repeats and keys read the card as before: the mark is the phone's alone."""
    assert practice_cards(plain_questions(_REPLY)) == practice_cards(_REPLY)


def test_every_card_is_marked_once_and_other_fences_are_left() -> None:
    other = "```answer\nh = 1.27 m\n```"
    reply = f"{_REPLY}\n{other}\n\n```quiz\n{json.dumps({**_CARD, 'label': 'Exercise 2'})}\n```\n"

    once = plain_questions(reply)

    assert [card["plain"] for card in _cards(once)] == [True, True]
    assert other in once
    assert plain_questions(once) == once


def test_a_card_that_does_not_read_is_left_as_written() -> None:
    broken = "Try this:\n\n```quiz\n{not json\n```\n"
    assert plain_questions(broken) == broken


def test_a_practice_reply_is_its_lead_and_its_cards() -> None:
    """The model doubted its first card in words; the card went, so the words go too."""
    card = f"```quiz\n{json.dumps(_CARD)}\n```"
    reply = (
        "Here's one to try with a new height.\n\n"
        "The card's marked answer is wrong, so here is the same problem with correct options.\n\n"
        f"{card}\n\nGood luck!\n"
    )
    state = SimpleNamespace(text=reply, ctx=SimpleNamespace(practising=True))

    done = practice_question(state)  # type: ignore[arg-type]

    assert done.startswith("Here's one to try with a new height.\n\n```quiz\n")
    assert "marked answer" not in done
    # What follows the last card stays: the server's source chips come there (review of #2836).
    assert done.rstrip().endswith("Good luck!")
    assert len(_cards(done)) == 1


@pytest.mark.parametrize(
    "above",
    [
        # Review of #2836: "why did you use 9.8? and give me a similar one", one request to
        # ``plan_of``, answered in two sections; the explanation was cut to a paragraph.
        "### Why 9.8\n\nIt is g, the acceleration due to gravity, in m/s².\n\nRounded, it is often 10."
        "\n\n### A similar problem\n\nTry this one.",
        # "Solve 2x + 3 = 11, then give me one like it": its working and answer card went.
        "**Given:** 2x + 3 = 11\n\n2x = 8\n\n```answer\nx = 4\n```\n\nNow one like it.",
    ],
)
def test_a_reply_that_answers_more_than_the_practice_keeps_it(above: str) -> None:
    reply = f"{above}\n\n```quiz\n{json.dumps(_CARD)}\n```\n"
    state = SimpleNamespace(
        text=reply, ctx=SimpleNamespace(practising=True, user_message_content="x")
    )

    done = practice_question(state)  # type: ignore[arg-type]

    assert done.startswith(above)
    assert [card["plain"] for card in _cards(done)] == [True]


@pytest.mark.parametrize(
    "reply_head",
    ["### Your turn\nGive this one a go.", "**Your turn**\nGive this one a go."],
)
def test_a_heading_line_above_the_lead_goes_and_the_lead_stays(reply_head: str) -> None:
    """Review of #2836: a heading with no blank line under it took its lead with it, or
    stayed as part of it."""
    reply = f"{reply_head}\n\n```quiz\n{json.dumps(_CARD)}\n```\n"
    state = SimpleNamespace(text=reply, ctx=SimpleNamespace(practising=True))

    done = practice_question(state)  # type: ignore[arg-type]

    assert done.startswith("Give this one a go.\n\n```quiz\n")


@pytest.mark.parametrize("heading", ["### Your turn", "**Your turn**"])
def test_a_heading_is_never_the_lead(heading: str) -> None:
    reply = f"{heading}\n\nGive this one a go.\n\n```quiz\n{json.dumps(_CARD)}\n```\n"
    state = SimpleNamespace(text=reply, ctx=SimpleNamespace(practising=True))

    assert practice_question(state).startswith("Give this one a go.\n\n```quiz\n")  # type: ignore[arg-type]


def test_a_practice_reply_with_no_card_is_left_as_written() -> None:
    reply = "I couldn't set one this time: ask me again?\n"
    state = SimpleNamespace(text=reply, ctx=SimpleNamespace(practising=True))
    assert practice_question(state) == reply  # type: ignore[arg-type]


def test_a_practice_reply_whose_card_went_is_only_the_line_saying_so() -> None:
    reply = f"Here's one to try, take your time.\n\n{LEFT_OUT['en']}\n"
    state = SimpleNamespace(text=reply, ctx=SimpleNamespace(practising=True))
    assert practice_question(state) == f"{LEFT_OUT['en']}\n"  # type: ignore[arg-type]
