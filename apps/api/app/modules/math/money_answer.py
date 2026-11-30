"""A sum of money a school formula works out shows as money: its currency, to the cent.

"3 pencils cost $1.20, how much do 10 cost?" was a checked card of ``4`` (2026-11-30): the
proportion's numbers had lost their dollar sign on the way in (``prepare`` reads "$1.20, …
$4" as maths and drops both), and the card said four of nothing. A formula's result is the
same kind of quantity as one of its inputs: a proportion's is its second term's (the cost of
3 is $1.20, so the cost of 10 is dollars), a percent of an amount, a discount, a price
before a change and interest are the amount's. When the message writes that input as money
($1.20, €12, 12 birr, ETB 12), the card shows the result in that currency, to the cent
($4.00), as a sum of money always is. A count asked of a price ("how many pencils for $4?")
is no sum of money, and keeps no sign.

Read from the message as the user typed it (``MathIntent._request_text``), whose signs are
still there.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.modules.math.schemas import MathIntent
from app.services.answer_fence import answer_header_and_value
from app.services.md_fence_scan import map_closed_fences
from app.services.solving import VerifiedMathBlock

_SIGNS = "$€£¥₹₦"
# Codes and words a currency is written as after (or, for a code, before) its amount.
# "pounds" is a weight too, so a pound is money only as "£".
_CODES = r"usd|eur|gbp|etb|inr|ngn|kes|jpy|cad|aud|zar|ghs|ksh"
_WORDS = r"dollars?|bucks|euros?|birr|rupees?|naira|shillings?|yen|rand|cedis?|francs?|pesos?"
_AMOUNT = r"(?P<num>\d[\d,]*(?:\.\d+)?)"
_WRITTEN = (
    re.compile(rf"\\?(?P<sign>[{re.escape(_SIGNS)}])\s?{_AMOUNT}"),
    re.compile(rf"(?<![\w.]){_AMOUNT}\s?(?P<sign>[{re.escape(_SIGNS)}])"),
    re.compile(rf"\b(?P<code>{_CODES})\s?{_AMOUNT}", re.I),
    re.compile(rf"(?<![\w.]){_AMOUNT}\s?(?P<code>{_CODES}|{_WORDS})\b", re.I),
)
# A word for a currency that has a sign: the card writes the sign.
_SIGN_OF = {"dollar": "$", "buck": "$", "usd": "$", "euro": "€", "eur": "€", "gbp": "£"}
_CENT = Decimal("0.01")


def written_currency(text: str, value: float) -> str | None:
    """The currency ``text`` writes ``value`` in: a sign ("$") or a code or word as written
    ("ETB", "birr"); None when the value is written as no money, or nowhere."""
    found: set[str] = set()
    for pattern in _WRITTEN:
        for match in pattern.finditer(text):
            try:
                amount = Decimal(match.group("num").replace(",", ""))
            except InvalidOperation:
                continue
            if amount != Decimal(str(value)):
                continue
            named = match.groupdict().get("sign") or match.group("code")
            found.add(_SIGN_OF.get(named.lower().rstrip("s"), named))
    # The same amount in two currencies says neither.
    return found.pop() if len(found) == 1 else None


def as_money(value: Decimal, currency: str) -> str:
    """``value`` to the cent in ``currency``: ``\\$4.00``, ``€36.00``, ``36.00\\ \\text{ETB}``."""
    cents = f"{value.quantize(_CENT, rounding=ROUND_HALF_UP):f}"
    if currency == "$":
        return rf"\${cents}"
    if currency in _SIGNS:
        return f"{currency}{cents}"
    return rf"{cents}\ \text{{{currency}}}"


def _second(intent: MathIntent) -> float | None:
    numbers = intent.stats_numbers or []
    return numbers[1] if len(numbers) == 3 else None


def _amount(intent: MathIntent) -> float | None:
    return intent.percent_base


# Each formula whose result is the kind of one of its inputs, and that input.
_SOURCE: dict[str, Callable[[MathIntent], float | None]] = {
    "direct_proportion": _second,
    **dict.fromkeys(
        (
            "percent",
            "percent_chain",
            "percent_increase",
            "percent_decrease",
            "discount",
            "original_before_decrease",
            "original_before_increase",
            "present_value",
            "simple_interest",
            "compound_interest",
            "compound_amount",
        ),
        _amount,
    ),
}


def _swap_card(text: str | None, answer: str, shown: str) -> str | None:
    """``text`` with each answer card that shows ``answer`` showing ``shown`` instead."""
    if not text:
        return text

    def swap(body: str) -> str:
        headers, value = answer_header_and_value(body)
        lines = [*headers, shown if value == answer else value]
        return "```answer\n" + "\n".join(lines) + "\n```"

    return map_closed_fences(text, "answer", swap)


def with_money_answer(intent: MathIntent, block: VerifiedMathBlock) -> VerifiedMathBlock:
    """``block`` with its answer shown as money when its formula's result is a sum of money
    (the module docstring); otherwise as it was."""
    source = _SOURCE.get(intent.school_op or "")
    request = intent._request_text or ""
    answer = (block.canonical_answer or "").strip()
    if source is None or not request or not answer or block.display_answer:
        return block
    value = source(intent)
    currency = written_currency(request, value) if value is not None else None
    if currency is None:
        return block
    try:
        amount = Decimal(answer)
    except InvalidOperation:
        return block  # not one plain value
    shown = as_money(amount, currency)
    said = block.text.rsplit(f"Verified result: {answer}", 1)
    return replace(
        block,
        display_answer=shown,
        text=f"Verified result: {shown}".join(said),
        worked_reply=_swap_card(block.worked_reply, answer, shown),
        direct_reply=_swap_card(block.direct_reply, answer, shown),
    )


def counts_for_money(intent: MathIntent) -> MathIntent:
    """A proportion asking how many a sum of money buys ("3 pencils cost $1.20. How many can
    I buy for $4?") pairs its third term with its second, both money: the count is the first
    term's kind, 3 * 4 / 1.20 = 10 pencils, never 1.20 / 3 * 4 = 1.6. Its terms are put in
    the order the formula reads them, cost first."""
    numbers = intent.stats_numbers or []
    request = intent._request_text or ""
    if intent.school_op != "direct_proportion" or len(numbers) != 3 or not request:
        return intent
    first, second, third = (written_currency(request, number) for number in numbers)
    if first is not None or second is None or third != second:
        return intent
    turned = intent.model_copy(update={"stats_numbers": [numbers[1], numbers[0], numbers[2]]})
    turned._request_text = intent._request_text
    return turned
