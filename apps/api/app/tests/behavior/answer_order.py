"""Two things a worked reply's reader sees, judged on the reply as it saves.

The answer comes once, at the end: a worked calculation (maths, physics, chemistry) opens
with its working, never with its result ("dont put answer before working", the owner,
2026-11-30). A line above the working that states a number a card shows, one the question
does not hold, is the answer said first.

A card whose quantity is money shows its currency, to the cent ("$4.00", never "4"); a count
asked of a price ("how many pencils for $4?") shows none.

Read independently of the finalize passes that hold them (``chat.worked_lead``,
``math.money_answer``, ``chat.card_money``), so the sweep fails if any pass undoes them.
"""

from __future__ import annotations

import re

from app.services.answer_fence import answer_fence_value

_CARD = re.compile(r"```answer\n(.*?)```", re.S)
# Where the working starts: its first label, or a first step as a heading.
_WORKING = re.compile(
    r"^[^\S\n]*(?:#{1,4}[^\S\n]+)?(?:\*\*)?(?:Given|Required|Find|Solution|Formula|Substitution"
    r"|Steps|Working|Step[^\S\n]+1\b)",
    re.I | re.M,
)
_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?")
_POWER = re.compile(r"\^\{?-?\d+\}?|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+")
_MONEY = re.compile(r"\\\$|[$€£¥₹₦]|\b(?:ETB|USD|EUR|GBP|birr|dollars?|euros?)\b", re.I)
_TO_THE_CENT = re.compile(r"\d\.\d\d(?!\d)")


def _numbers(text: str) -> set[str]:
    return {number.rstrip("0").rstrip(".") if "." in number else number for number in
            _NUMBER.findall(text.replace(",", ""))}  # fmt: skip


def cards(final: str) -> list[str]:
    """The value each answer card shows."""
    return [answer_fence_value(body) for body in _CARD.findall(final)]


def answer_before_working(final: str, question: str) -> str | None:
    """What a worked reply says of its result before its working, or None."""
    shown = cards(final)
    if not shown:
        return "no answer card"
    first_card = final.find("```answer")
    working = _WORKING.search(final)
    start = working.start() if working is not None and working.start() < first_card else first_card
    lead = final[:start]
    early = _numbers(lead) & _numbers(_POWER.sub(" ", " ".join(shown))) - _numbers(question)
    return f"states {sorted(early)} before its working" if early else None


def card_money_problem(final: str, *, money: bool) -> str | None:
    """A money card without its currency or its cents, or a count with a currency."""
    shown = cards(final)
    if not shown:
        return "no answer card"
    for value in shown:
        named = _MONEY.search(value) is not None
        if money and not named:
            return f"a sum of money with no currency: {value!r}"
        if money and not _TO_THE_CENT.search(value):
            return f"a sum of money not to the cent: {value!r}"
        if not money and named:
            return f"a count shown as money: {value!r}"
    return None
