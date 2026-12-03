"""The notes under a money reply: today's average beside the user's rate, and how a bare
amount beside a price was read.

The server writes it, so the average, its date and its source are exactly what the
checked lookup found (``rates.py``). A rate further than ``money_unrealistic_ratio``
from the average either way "is not realistic"; any other gets the average "for
reference"; a rate that is the average (the user gave none) says so. No average, no note.
An average standing in for the kind asked (the new-car one for a used car) says so, and
judges no rate unrealistic: a used-car rate far above the new-car average is ordinary.
Neither does an average of kinds priced far apart (``RateLookup.spread``: every savings
account, big banks at almost nothing beside high-yield accounts near 4%): 4% is an ordinary
high-yield rate, never "not realistic" beside a 0.37% national average (2026-11-02). Only
an average of the same kind is a bar; any other is for reference, said with what it is.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from functools import partial

from app.modules.money.numbers import day_text, money_text, percent_text
from app.modules.money.periods import rate_words
from app.modules.money.rates import MarketRate
from app.modules.money.read import MoneyRequest
from app.modules.money.solve import Worked, rate_name
from app.services.text.text_normalize import SENTENCE_OR_LINE_BREAK


def reading_note(request: MoneyRequest, reply: str = "") -> str | None:
    """How a bare amount beside a price was read, so a misread shows (``purchase``).

    A reply that already says the reading ("treated your $60,000 as the down payment on
    the $400,000 price", live 2026-10-25) gets only the line that puts a misread right."""
    amount, price = request.values.get("amount"), request.price
    if amount is None or price is None:
        return None
    cash = partial(money_text, currency=request.currency)
    if request.guessed == "down" and request.down is not None:
        down = cash(request.down)
        if states_reading(reply, request.down, price, as_down=True):
            return f"If {down} is the loan, not the down payment, say so."
        return (
            f"**Read as:** {down} is the down payment on the {cash(price)} price, so the "
            f"loan is {cash(amount)}. If {down} is the loan, say so."
        )
    if request.guessed == "loan":
        if states_reading(reply, amount, price, as_down=False):
            return f"If {cash(amount)} is the down payment, not the loan, say so."
        return (
            f"**Read as:** {cash(amount)} is the loan on the {cash(price)} price. "
            "If it is the down payment, say so."
        )
    return None


# The guessed sum read as a down payment, or as the loan, right beside it: "$60,000 as the
# down payment", "a down payment of $60,000", "$60k down"; "a $60,000 loan", "borrow $60,000".
_AS_DOWN_AFTER = re.compile(
    r"^\W{0,3}(?:(?:as|is|for)\s+(?:the|your|a)\s+|in\s+)?down(?:[\s-]?payment)?\b",
    re.IGNORECASE,
)
_AS_DOWN_BEFORE = re.compile(r"\bdown[\s-]?payment\s+(?:of\s+|is\s+)?\W{0,3}$", re.IGNORECASE)
_AS_LOAN_AFTER = re.compile(
    r"^\W{0,3}(?:(?:as|is)\s+(?:the|your|a)\s+)?(?:loan|mortgage)\b", re.IGNORECASE
)
_AS_LOAN_BEFORE = re.compile(
    r"\b(?:loan(?:\s+amount)?|borrow(?:ing)?|financ\w*)\s+(?:of\s+|is\s+)?\W{0,3}$", re.IGNORECASE
)
_SUM = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s?([km]\b)?", re.IGNORECASE)
_SCALE = {"k": 1_000, "m": 1_000_000}
_NEARBY = 40


def states_reading(reply: str, guessed: float, price: float, as_down: bool) -> bool:
    """One sentence of ``reply`` says the guessed sum is the down payment (``as_down``) or
    the loan, beside the price: the reading the note would say, not the other one."""
    after, before = (
        (_AS_DOWN_AFTER, _AS_DOWN_BEFORE) if as_down else (_AS_LOAN_AFTER, _AS_LOAN_BEFORE)
    )
    for sentence in SENTENCE_OR_LINE_BREAK.split(reply or ""):
        found = list(_SUM.finditer(sentence))
        if price not in {_value(match) for match in found}:
            continue
        for match in found:
            if _value(match) != guessed:
                continue
            ahead = sentence[match.end() : match.end() + _NEARBY]
            behind = sentence[max(0, match.start() - _NEARBY) : match.start()]
            if after.match(ahead) or before.search(behind):
                return True
    return False


def _value(match: re.Match[str]) -> float:
    return float(match.group(1).replace(",", "")) * _SCALE.get((match.group(2) or "").lower(), 1)


def market_note(worked: Worked, average: MarketRate | None, ratio: float) -> str | None:
    if average is None:
        return None
    rate_input = rate_name(worked.product)
    rate = worked.values[rate_input]
    source = f"[{average.source_title}]({average.source_url})"
    when = day_text(average.as_of)
    level = percent_text(average.value)
    caveat = " ".join(("", *(said for said in (average.caveat, average.spread) if said)))
    if rate_input in worked.assumed:
        return (
            f"**Note:** this uses today's average {average.name} in {average.country}, "
            f"{level} as of {when} ({source}).{caveat}"
        )
    unrealistic = average.value <= 0 or not average.value / ratio <= rate <= average.value * ratio
    if unrealistic and not caveat:
        said = percent_text(rate)
        if worked.rate_per != 1:
            # "2% a month (24% a year)": the user's words, and the yearly rate an average is.
            said = f"{rate_words(rate, worked.rate_per)} ({said} a year)"
        return (
            f"**Note:** {said} is not a realistic {average.name}. As of {when}, "
            f"the average in {average.country} is {level} ({source})."
        )
    return f"{_reference_head(average)} is {level} as of {when} ({source}).{caveat}"


def _reference_head(average: MarketRate) -> str:
    return f"{_FOR_REFERENCE} {average.name} in {average.country}"


_FOR_REFERENCE = "**Note:** for reference, the average"


def said_before(note: str, earlier: Sequence[str]) -> bool:
    """A note for reference that an earlier reply in the turn's window (``earlier``, the chat's
    recent messages) gave for the same average: said again only once it has left the window.
    "For reference, the average savings account interest rate (APY) in the United
    States is 0.38%" stood under every turn of one savings chat (500-turn chat test,
    2026-12-03). A note that judges the rate or says the rate is the average stays: it is about
    this turn's numbers."""
    if not note.startswith(_FOR_REFERENCE):
        return False
    # The average, its level and its date: a changed average is said again.
    head = note.split(" ([", 1)[0]
    return any(head in reply for reply in earlier)
