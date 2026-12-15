"""The practice problem a chat is on, and the read's question whether a message asks to see it
worked out (``practice_shown``).

A practice problem is open from the reply that sets it (one plain card, ``practice_question``)
until the reply after its answer: "Show me how" may come right after the card, before any
answer, or after the reply that graded it ("Correct! The bus covers 45 km/h …"), right or
wrong (the owner's chat, 2026-12-15). A grade names an option of the card (its value or its
words); a reply that sets no card and names none answered something else, and no problem is
open after it.

The question is asked only then, in the cards' call of the turn's read (``turn_decision``).
Measured on 4 chats of that kind (the card alone, graded right, graded wrong and reworked,
graded right and offering "a slightly trickier one") x 19 asks in eight languages and 21
look-alikes, 2 runs each: every ask read yes (lowest 0.69), every look-alike no (highest
0.18: "go on"); "do it" and "sure, show me" right after the card (0.83, 0.59) ask it solved,
and count either way. The read's follow alone took "Show me how" and "walk me through it" after the
offer of a trickier one for a yes to it (``tests/behavior/practice_shown_eval.py``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.modules.chat.practice_question import sets_practice_card
from app.modules.chat.quiz_cards import PracticeCard, practice_cards

# The Decider's question (``decider_read.decision_fields`` reads its answer).
SHOWS_WORKING = "shows_working"
_QUESTION_CHARS = 300
# A number as a grade or an option writes it: "45", the 60 of "60\,\mathrm{km/h}".
_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?(?!\d)")


def _replies(recent: Sequence[Any] | None) -> list[str]:
    return [
        content
        for row in recent or []
        if getattr(row, "role", None) == "assistant"
        and isinstance(content := getattr(row, "content", None), str)
    ]


def _one_card(reply: str) -> PracticeCard | None:
    """The practice problem ``reply`` sets: its one plain card (several leave "how?" open)."""
    if not sets_practice_card(reply):
        return None
    cards = practice_cards(reply)
    return cards[0] if len(cards) == 1 else None


def _names_an_option(reply: str, card: PracticeCard) -> bool:
    """``reply`` names one of the card's options: every number it writes, or its words."""
    said = set(_NUMBER.findall(reply))
    folded = reply.casefold()
    for option in card.options:
        numbers = set(_NUMBER.findall(option))
        if numbers and numbers <= said:
            return True
        if not numbers and option.strip() and option.strip().casefold() in folded:
            return True
    return False


def open_practice_card(recent: Sequence[Any] | None) -> PracticeCard | None:
    """The practice problem the chat is on (the module docstring), or None. ``recent``: the
    chat before the message, oldest first."""
    replies = _replies(recent)
    if not replies:
        return None
    if (card := _one_card(replies[-1])) is not None:
        return card
    if len(replies) < 2 or practice_cards(replies[-1]):
        return None
    card = _one_card(replies[-2])
    return card if card is not None and _names_an_option(replies[-1], card) else None


def shows_working_question(recent: Sequence[Any] | None) -> dict[str, dict[str, Any]]:
    """The read's question while a practice problem is open; none otherwise."""
    card = open_practice_card(recent)
    if card is None:
        return {}
    return {
        SHOWS_WORKING: {
            "type": "noul",
            "instructions": (
                "The assistant set the user the practice problem "
                f"{card.question[:_QUESTION_CHARS]!r}. Does the user's last message ask to see "
                "how that problem is solved or worked out, in any words or language (how?, "
                "even the one word How alone, show me how, how did you get that, why is that "
                "the answer, explain, walk me through it, the steps, solve it for me)? Not "
                "their own answer to it, a yes to another problem or to an offer, a request "
                "for another problem, a thanks or a reaction, a new problem, or a question "
                "about something else."
            ),
        }
    }
