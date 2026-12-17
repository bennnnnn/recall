"""The question a card is graded by: the message, or the problem a follow-up continues.

"An ideal gas occupies 2.00 L at 25 C … Give three significant figures" was carded 2.17 L;
its follow-up, "What if I genuinely double the absolute temperature?", worked 4.00 L and was
carded 4 L, and "Can we do it by counting moles first?" after 25.0 mL of 2.00 M worked
0.400 M and was carded 0.40 M (student chat QA, 2026-12-17): the follow-up names no value
and asks no precision, so the card had neither the precision asked nor the data's figures.

A message that asks a precision or states a measured value is its own question. One that does
neither, writes no number of its own, and is not read as standing alone, continues the problem
of the newest of the user's last few lines that does: the card is graded by that line and the
message together. "What is the square root of 2?" after "Round 22/7 to the nearest whole
number" is its own question, never carded 1 (review of #3109).
"""

from __future__ import annotations

import re
from typing import Any

from app.modules.chat.continuation_subject import exchange_pairs
from app.modules.chat.decision.follow_kinds import stands_alone
from app.modules.chat.worked.card_working import measured
from app.services.stem.rounding_rule import RULE, asked_precision

# A number of the message's own: it is a problem of its own, not the earlier one's.
_DIGIT = re.compile(r"\d")
# How many of the user's lines before the message a follow-up may continue.
_BACK = 3
# A number and the word after it: "2.00 L", "25 C", "100.0 mL" (the word is read as a unit).
_VALUE = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?\s?([A-Za-zµΩ°][\w/·^°]{0,12})")


def _grades(text: str) -> bool:
    """``text`` asks a precision or states a measured value."""
    if asked_precision(text) != RULE:
        return True
    return any(measured(unit) for unit in _VALUE.findall(text))


def card_question(ctx: Any) -> str:
    """The text the cards of the reply to the turn's message are graded by (the module
    docstring); ``ctx`` the turn's ``StreamContext``."""
    question = getattr(ctx, "user_message_content", None) or ""
    recent = getattr(ctx, "recent_messages", None)
    if _grades(question) or _DIGIT.search(question) or not isinstance(recent, list):
        return question
    if stands_alone(ctx):
        return question  # the turn's read: a new question, not one on the last reply
    earlier = [text for role, text in exchange_pairs(recent) if role == "user"]
    if earlier and earlier[-1].strip() == question.strip():
        earlier.pop()  # the window may end on the message itself
    for text in reversed(earlier[-_BACK:]):
        if _grades(text):
            return f"{text}\n{question}"
    return question
