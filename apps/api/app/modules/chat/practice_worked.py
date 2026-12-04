# ruff: noqa: RUF001, RUF002 -- a card writes its minus signs as they come.
"""A practice card is never the problem whose answer is on the screen.

The STEM chat (2026-12-03/04, p-a#84): after "yes" to "Want to try a similar problem?", the
reply worked a new problem out (a 2.0 kg mass on a 50 N/m spring, T = 1.26 s, in its answer
card) and then set that very problem as the practice card, its key 1.257 s already on the
screen above it.

So a card counts as asked already (``practice_asked.hold_new_practice``, which drops it, or
gives way to a fresh card on the same idea) when its question's numbers are the givens of a
problem worked out (this reply above the card, or the last reply: its Given block, else the
message it answered) and its key's value is one an answer card there holds, within the
rounding a card writes it to. A card on another problem with the same small numbers (log base
3 after log base 2) has other givens.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.modules.chat.quiz_cards import PracticeCard
from app.modules.chat.quiz_values import read_value
from app.modules.chat.worked.card_walk import answer_cards

_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.]*\d)")
_GROUPED = re.compile(r"(?<=\d)(?:,|\\,|\{,\})(?=\d{3}(?!\d))")
# A unit's power: "m/s^2", "\\mathrm{m/s}^{2}", "cm^3".
_UNIT_POWER = re.compile(r"(?<=[A-Za-z}])\^\{?-?\d+\}?")
# A question with fewer numbers than this is no one problem's (a "what is 2 + 2?" asks any).
_GIVENS = 2
# A worked solution's givens: from "**Given**" to its next bold heading.
_GIVEN = re.compile(r"\*\*Given\*\*(?P<block>.*?)(?=\n\s*\*\*|\Z)", re.DOTALL)
# A key this close to an answer card's value is that value, rounded.
_ROUNDING = 0.01


def _numbers(text: str) -> set[float]:
    """The sizes of the numbers ``text`` writes: a unit's power ("m/s^2") is none, and a sign
    the question and the Given block may set apart ("−4", "4 to the left") is no part of it."""
    plain = _UNIT_POWER.sub("", _GROUPED.sub("", text)).replace("−", "-")
    return {abs(float(found)) for found in _NUMBER.findall(plain)}


def _answers(text: str) -> list[float]:
    """The values the answer cards in ``text`` hold."""
    found: list[float] = []
    for card in answer_cards(text):
        found += sorted(_numbers(card.body(text).replace("verified: true", "")))
    return found


def _problem(text: str, *, message: bool) -> set[float] | None:
    """The numbers of the problem ``text`` works: its Given block's, or a message's own."""
    found = _GIVEN.search(text)
    if found is not None:
        return _numbers(found["block"])
    return _numbers(text) if message else None


def worked_already(card: PracticeCard, reply: str, earlier: Sequence[str]) -> bool:
    """The card asks the problem ``reply`` (above its cards) or the last reply works out, the
    message before it stating it (``earlier``: that reply, then that message): the same
    givens, and its key an answer card's value (the module docstring)."""
    givens = _numbers(card.question)
    key = read_value(card.right) if card.right is not None else None
    if len(givens) < _GIVENS or key is None or len(key.numbers) != 1:
        return False
    above = reply.split("```quiz", 1)[0]
    worked = [(above, _problem(above, message=False))]
    if earlier:
        stated = _problem(earlier[0], message=False)
        if stated is None and len(earlier) > 1:
            stated = _problem(earlier[1], message=True)
        worked.append((earlier[0], stated))
    value = key.numbers[0]
    return any(
        problem == givens
        and any(
            abs(value - answer) <= _ROUNDING * max(abs(value), 1e-9) for answer in _answers(text)
        )
        for text, problem in worked
    )


def earlier_texts(recent: Sequence[Any]) -> list[str]:
    """The last reply and the message it answered."""
    rows = list(recent)
    for at in range(len(rows) - 1, -1, -1):
        if getattr(rows[at], "role", None) != "assistant":
            continue
        texts = [getattr(rows[at], "content", None)]
        if at > 0 and getattr(rows[at - 1], "role", None) == "user":
            texts.append(getattr(rows[at - 1], "content", None))
        return [text for text in texts if isinstance(text, str)]
    return []
