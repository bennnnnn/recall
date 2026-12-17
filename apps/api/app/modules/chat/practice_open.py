"""The practice problem a chat is on, and the read's question whether a message asks to see it
worked out (``practice_shown``).

A practice problem is open from the reply that sets it (one plain card, ``practice_question``)
until the reply after its answer: "Show me how" may come right after the card, before any
answer, or after the reply that graded it ("Correct! The bus covers 45 km/h …"), right or
wrong (the owner's chat, 2026-12-15). The intervening user message must select an option.
The production question bundle is exercised by tests/behavior/practice_shown_eval.py.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.modules.chat.practice_question import sets_practice_card
from app.modules.chat.quiz_cards import PracticeCard, practice_cards

# The Decider's question (``decider_read.decision_fields`` reads its answer).
SHOWS_WORKING = "shows_working"
PLAIN_WORKING = "plain_working"
_QUESTION_CHARS = 300


def _one_card(reply: str) -> PracticeCard | None:
    """The practice problem ``reply`` sets: its one plain card (several leave "how?" open)."""
    if not sets_practice_card(reply):
        return None
    cards = practice_cards(reply)
    return cards[0] if len(cards) == 1 else None


def _option_text(text: str) -> str:
    """Compare option text with the learner's decimal and space-grouped quantities."""
    text = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}\b)", "", text.casefold())
    return re.sub(
        r"(\d+)[.,](\d+)", lambda m: (m[1] + "." + m[2]).rstrip("0").rstrip("."), text
    ).strip()


def _picked(card: PracticeCard, text: str) -> bool:
    if card.option_said(text) is not None:
        return True
    pick = text.strip().strip("().!?").strip().upper()
    if len(pick) == 1 and "A" <= pick < chr(ord("A") + len(card.options)):
        return True
    said = _option_text(text)
    normalized = [_option_text(option) for option in card.options]
    if said and said in normalized:
        return True
    # A learner can type just the measured value when it identifies one option.
    return (
        bool(re.fullmatch(r"[+-]?\d+(?:\.\d+)?", said))
        and sum(option.split(maxsplit=1)[:1] == [said] for option in normalized) == 1
    )


def open_practice_card(recent: Sequence[Any] | None) -> PracticeCard | None:
    """The last card, or the card just answered by the user before its grading reply."""
    rows = [
        (row.role, row.content)
        for row in recent or []
        if getattr(row, "role", None) in {"assistant", "user"}
        and isinstance(getattr(row, "content", None), str)
    ]
    # The window can already include the current user line.
    if rows and rows[-1][0] == "user":
        rows.pop()
    if not rows or rows[-1][0] != "assistant":
        return None
    if card := _one_card(rows[-1][1]):
        return card
    if (
        len(rows) < 3
        or rows[-3][0] != "assistant"
        or rows[-2][0] != "user"
        or practice_cards(rows[-1][1])
    ):
        return None
    card = _one_card(rows[-3][1])
    return card if card and _picked(card, rows[-2][1]) else None


def shows_working_question(recent: Sequence[Any] | None) -> dict[str, dict[str, Any]]:
    """The read's question while a practice problem is open; none otherwise."""
    card = open_practice_card(recent)
    if card is None:
        return {}
    return {
        PLAIN_WORKING: {
            "type": "noul",
            "instructions": "Does the user ask only to see the original working, without specifying "
            "any extra requirement for units, language, explanation style, format or another result?",
        },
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
        },
    }
