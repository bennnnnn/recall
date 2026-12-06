"""The money block the model reads before the user's message: numbers to copy, never redo.

The model writes the answer's words; the app worked the numbers and adds the market note
and the calculator card under the reply, so the block tells it not to write either. A
follow-up ("what if i only do 3 years instead") gets the earlier request worked again with
its change, and is told those are the answer: the free model once redid the change from
the earlier reply's numbers and was off by dollars (live, 2026-10-25).
"""

from __future__ import annotations

import math
from functools import partial

from app.modules.money.catalog import Product
from app.modules.money.fence import slider_range
from app.modules.money.numbers import day_text, money_text, percent_text
from app.modules.money.periods import FREQUENCIES, rate_words
from app.modules.money.rates import MarketRate
from app.modules.money.read import MoneyRequest
from app.modules.money.solve import Worked, missing, rate_name
from app.modules.money.standing import term_name
from app.services.stem.workout import WORKOUT_PROMPT_RULE

# Every money block opens with this: the turn's numbers are the app's.
MONEY_HEADER = "Money, worked by the app"
# A sum nobody gave is never worked into the answer: "adding $50 a month ... would save you
# part of the interest" grew into "about $250 to $270" and then a defended "$250" where the
# extra the user took up saves $291.73 (round 2 live chat, 2026-12-06, jordan#9-11).
MONEY_NO_INVENTED_SUM = (
    "Never choose a sum the user did not give (an extra payment, a deposit, a price) and "
    "work figures for it: ask for the sum, and the app works it."
)
MONEY_REPLY_RULES = (
    "Answer in a few short lines: the main result first, then the other results, and say "
    "which values were assumed. Copy these numbers exactly; never recompute them. "
    f"{MONEY_NO_INVENTED_SUM} Under "
    "your reply the app adds a calculator card with sliders and, when it found one, a "
    "note with today's average rate: do not write your own calculator, scenario table, "
    "chart or market-rate note, and do not state any average or market rate yourself."
)
# A lesson's money problem (``worked_problem``): the working a student hands in, in the
# layout every subject's worked reply uses (``services/stem/workout.py``: the formula heading
# names its formula, never a bare **Formula**), with every number the app's.
MONEY_WORKED_RULES = (
    "Lay the answer out for the student as a worked problem from a lesson. "
    f"{WORKOUT_PROMPT_RULE} The formula is the standard one the result comes from "
    "(`**Compound interest formula**`), in LaTeX, and **Answer** gives the result in words "
    "that answer the question. Copy every number from Inputs and Results exactly; never "
    "work out an intermediate value or a result yourself. Say which values were assumed. "
    f"{MONEY_NO_INVENTED_SUM} "
    "Under your reply the app adds a calculator card with sliders and, when it found one, "
    "a note with today's average rate: do not write your own calculator, scenario table, "
    "chart or market-rate note, and do not state any average or market rate yourself."
)
MONEY_FOLLOW_UP = (
    "Answer for the earlier request with this change: {changes}. The inputs and results "
    "below already include the change and are this turn's answer; never work the change "
    "out yourself or carry numbers over from an earlier reply."
)
# The average stands in for the kind asked: "used car" for the new-car average.
MONEY_STAND_IN = (
    "Today's average {name} is not a {kind} rate: {caveat} Say so in the reply, and "
    "never call it a {kind} rate."
)
# A follow-up whose rate (today's average for its own kind and term) is not the one the
# last reply showed: the change looks like it moved the rate on its own otherwise.
MONEY_RATE_CHANGED = (
    "The rate is {rate}, not the {shown} the last reply used: it is today's average {name} "
    "for this request. Say that the rate changed and why."
)
# A bare amount beside a price, read as the down payment or the loan (``purchase``).
MONEY_GUESSED = (
    "Take the amount given as the {what} on the {price} price. The app writes "
    "a note saying so under the reply; do not repeat it."
)
# A turn about the chat's loan with no card of its own (``standing``): a header of its own,
# since the turn is no money turn (no card, no note, a sum it asks is still solved).
MONEY_STANDING_HEADER = "Money discussed earlier, worked by the app"
MONEY_STANDING = (
    "Use these figures, worked by the app, for the earlier {kind} still under discussion. "
    "If your reply states a payment, interest or total for it, copy them from "
    "here exactly; never compute one yourself. For a term or rate not listed here, say the "
    "calculator on the earlier reply gives it with its sliders; do not estimate it. "
    f"{MONEY_NO_INVENTED_SUM} "
    "Do not repeat the figures unless the message asks about them."
)
# Two options that differ in one value ("a 3yr loan vs 5yr loan on 8k at 8%"): both worked,
# with what one costs beside the other, so the reply never subtracts (round 2, jordan#155).
MONEY_COMPARED = (
    "Two options, differing only in the {what}: {first} and {second}. "
    "Both are worked below; compare them with these numbers only, never with your own. The "
    "card under the reply shows the first option."
)
# Said only when the second option lies on the first's sliders: a 100k loan beside a 5k one's
# 1,000-20,000 slider is no value the user can reach (review of #2878).
MONEY_COMPARED_REACH = "Its sliders reach the other."
MONEY_RATE_MISSING = (
    "Ask one short question for the interest rate their lender or card quoted: none was "
    "given and no current average was found. Do not guess one."
)
# A request read from the chat missing more than its rate (``read_check``).
MONEY_AMOUNT_MISSING = (
    "The app works the numbers from the {what}, which the user has not given yet. Do not "
    "choose a value or compute a payment or a total yourself: ask for it in one short "
    "question, and say the app will work the figures and add a calculator."
)
# "Can I afford a $1 million home?": the price beside what the income borrows.
MONEY_PRICE_ASKED = (
    "The home asked about costs {price}: compare it with the most the income can borrow, "
    "plus any down payment the user has."
)
MONEY_RATES_FOUND = (
    "Answer with this rate, its date and its source link, in one or two lines; do not "
    "state any other rate as current."
)
MONEY_RATES_MISSING = (
    "No checked average was found for this. Give a current figure only from search "
    "results in this turn, with its date and source; otherwise say you could not find "
    "today's figure. Never estimate one."
)

_INPUT_WORDS = {
    "amount": "amount",
    "rate": "yearly rate",
    "apr": "APR",
    "years": "term in years",
    "months": "term in months",
    "balance": "balance",
    "payment": "monthly payment",
    "start": "starting amount",
    "deposit": "monthly deposit",
    "income": "yearly gross income",
    "debts": "monthly payments on other debts",
    "goal": "goal",
    "extra": "extra paid each month on top of the payment",
}
# How often savings compound (``per_year``), in the reply's words.
_COMPOUNDING_WORDS = {
    1: "yearly",
    2: "twice a year",
    4: "quarterly",
    12: "monthly",
    52: "weekly",
    365: "daily",
}
_OUTPUT_WORDS = {
    "payment": "monthly payment",
    "interest": "total interest",
    "total": "total paid",
    "months": "months to pay off",
    "balance": "final balance",
    "deposited": "total deposited",
    "most_loan": "the most the income can borrow",
    "most_payment": "the most monthly payment for the home",
    "needed": "monthly deposit needed",
}


def money_block(
    request: MoneyRequest,
    worked: Worked | None,
    average: MarketRate | None,
    *,
    shown_rate: float | None = None,
    worked_problem: bool = False,
    versus: Worked | None = None,
) -> str:
    product = request.product
    kind = _kind(request)
    head = f"{MONEY_HEADER}: {kind}."
    if request.rates_only:
        return "\n".join((head, _rates_line(request, average)))
    if worked is None:
        return "\n".join((head, _missing_line(request)))
    lines = [head]
    if request.changed:
        lines.append(MONEY_FOLLOW_UP.format(changes="; ".join(_changes(request, worked))))
    if request.guessed and request.price is not None:
        what = "down payment" if request.guessed == "down" else "loan"
        lines.append(
            MONEY_GUESSED.format(what=what, price=money_text(request.price, request.currency))
        )
    if request.currency:
        lines.append(f"Currency: {request.currency}.")
    if request.price is not None and request.down is not None and not request.changed:
        lines.append(_bought(request, worked))
    lines.append(
        "Inputs: " + "; ".join(_inputs(product, worked, request.proposed, request.currency)) + "."
    )
    if versus is not None:
        lines += _compared(product, worked, versus, request.currency)
    else:
        lines.append("Results: " + "; ".join(_outputs(product, worked, request.currency)) + ".")
    if product.basis:
        lines.append(product.basis)
    if product.family == "afford" and request.price is not None:
        lines.append(MONEY_PRICE_ASKED.format(price=money_text(request.price, request.currency)))
    stand_in = _stand_in(request, average)
    assumed_rate = rate_name(product) in worked.assumed
    if stand_in and assumed_rate:
        lines.append(stand_in)
    rate = worked.values[rate_name(product)]
    if assumed_rate and average and shown_rate is not None and round(shown_rate, 2) != rate:
        lines.append(
            MONEY_RATE_CHANGED.format(
                rate=percent_text(rate), shown=percent_text(shown_rate), name=average.name
            )
        )
    lines.append(MONEY_WORKED_RULES if worked_problem else MONEY_REPLY_RULES)
    return "\n".join(lines)


def _kind(request: MoneyRequest) -> str:
    """What the block calls the request: "used car", "savings goal"."""
    product = request.product
    name = product.said or product.key.replace("_", " ")
    return " ".join(word for word in (request.variant, name) if word)


def _bought(request: MoneyRequest, worked: Worked) -> str:
    """The price, the money down and the loan, and what the thing costs with the loan paid:
    "Total paid: $8,124.11, including the $2,000.00 down payment" was the loan's total alone
    (round 2 live chat, 2026-12-06, jordan#7)."""
    cash = partial(money_text, currency=request.currency)
    line = (
        f"Price {cash(request.price or 0)}; down payment {cash(request.down or 0)}; "
        f"so the amount borrowed is {cash(worked.values['amount'])}."
    )
    total = worked.outputs.get("total")
    if total is None or request.down is None:
        return line
    return (
        f"{line} The total paid on the loan leaves the down payment out; with it, the "
        f"{request.product.goods_word or 'purchase'} costs {cash(total + request.down)} in all."
    )


def _compared(product: Product, first: Worked, second: Worked, currency: str) -> list[str]:
    """Two options that differ in some inputs: each one's results, and the second's less the
    first's, so the reply compares the server's numbers."""
    differ = [
        item.name for item in product.inputs if first.values[item.name] != second.values[item.name]
    ]
    what = " and ".join(_INPUT_WORDS.get(name, name) for name in differ)

    def option(worked: Worked) -> str:
        return ", ".join(
            _value_text(name, worked.values[name], product, currency) for name in differ
        )

    compared = MONEY_COMPARED.format(what=what, first=option(first), second=option(second))
    if _reaches(product, first, second, differ):
        compared = f"{compared} {MONEY_COMPARED_REACH}"
    lines = [
        compared,
        f"Results with {what} {option(first)}: "
        + "; ".join(_outputs(product, first, currency))
        + ".",
        f"Results with {what} {option(second)}: "
        + "; ".join(_outputs(product, second, currency))
        + ".",
    ]
    gaps = []
    for item in product.outputs:
        low, high = first.outputs.get(item.name), second.outputs.get(item.name)
        # Months count too (two deposits' time to a goal), and an output the change leaves
        # alone says nothing (review of #2878).
        if low is None or high is None or item.format not in ("money", "months"):
            continue
        if math.isclose(low, high, abs_tol=0.005):
            continue
        if item.format == "months" and _shown_months(low) == _shown_months(high):
            continue  # 20.04 and 19.96 both show as 20: no "0 more" (review of #2888)
        words = item.said or _OUTPUT_WORDS.get(item.name, item.name)
        if item.labelled_by == "payments":
            words = f"{FREQUENCIES[_payments(first)].adjective} payment"
        more = "more" if high >= low else "less"
        if item.format == "months":
            # The gap between the two months as shown, never a third figure: 33.7 and 20.1 are
            # 13.6 apart, not 13.6763 (review of #2878).
            amount = _months_text(abs(_shown_months(high) - _shown_months(low)))
        else:
            amount = money_text(abs(high - low), currency)
        gaps.append(f"{words} {amount} {more}")
    if gaps:
        lines.append(f"With {what} {option(second)} instead: " + "; ".join(gaps) + ".")
    return lines


def _reaches(product: Product, first: Worked, second: Worked, differ: list[str]) -> bool:
    """Each value the second option changes lies on the slider the card gives the first's."""
    for name in differ:
        item = product.input(name)
        if item is None:
            return False
        value = first.values[name]
        low, high, _ = slider_range(item.span, value, None)
        if not min(low, value) <= second.values[name] <= max(high, value):
            return False
    return True


def _shown_months(value: float) -> float:
    """A count of months as the block shows it: whole, else to one decimal."""
    return value if float(value).is_integer() else round(value, 1)


def _months_text(value: float) -> str:
    value = _shown_months(value + 0.0)
    return f"{value:g}" if float(value).is_integer() else f"{value:.1f}"


def _missing_line(request: MoneyRequest) -> str:
    """What the block asks for when nothing was worked: the rate, when it is all that is
    missing, else the other inputs the user has not given ("yearly gross income")."""
    rate = rate_name(request.product)
    others = [name for name in missing(request) if name != rate]
    if not others:
        return MONEY_RATE_MISSING
    what = " and ".join(_INPUT_WORDS.get(name, name) for name in others)
    return MONEY_AMOUNT_MISSING.format(what=what)


def _changes(request: MoneyRequest, worked: Worked) -> list[str]:
    """What the follow-up changed, in the block's words ("term in months 36")."""
    product = request.product
    changes = []
    for name in request.changed:
        value = _value_text(name, worked.values[name], product, request.currency)
        if name == "amount" and request.down is not None and request.price is not None:
            changes.append(
                f"a down payment of {money_text(request.down, request.currency)} off the price "
                f"{money_text(request.price, request.currency)}, so the amount borrowed is {value}"
            )
        else:
            changes.append(f"{_INPUT_WORDS.get(name, name)} {value}")
    return changes


def _stand_in(request: MoneyRequest, average: MarketRate | None) -> str:
    if average is None or not average.caveat:
        return ""
    kind = _kind(request)
    return MONEY_STAND_IN.format(name=average.name, kind=kind, caveat=average.caveat)


def _rates_line(request: MoneyRequest, average: MarketRate | None) -> str:
    if average is None:
        return MONEY_RATES_MISSING
    line = (
        f"Today's average {average.name} in {average.country}: {percent_text(average.value)} "
        f"as of {day_text(average.as_of)}, from {average.source_title} ({average.source_url}). "
        f"{MONEY_RATES_FOUND}"
    )
    stand_in = _stand_in(request, average)
    return f"{line} {stand_in}" if stand_in else line


def _value_text(name: str, value: float, product: Product, currency: str = "") -> str:
    item = product.input(name)
    if item is not None and item.format == "percent":
        return percent_text(value)
    if item is not None and item.format in ("years", "months"):
        return f"{value:g}"
    return money_text(value, currency)


def _inputs(
    product: Product, worked: Worked, proposed: tuple[str, ...] = (), currency: str = ""
) -> list[str]:
    parts = []
    for item in product.inputs:
        value = _value_text(item.name, worked.values[item.name], product, currency)
        text = f"{_INPUT_WORDS.get(item.name, item.name)} {value}"
        if item.name in worked.assumed:
            text += " (assumed: the user did not say)"
        elif item.name in proposed:
            text += " (proposed in an earlier reply: the user did not say)"
        elif item.name == rate_name(product) and worked.rate_per != 1:
            # "2% a month" is worked as 24% a year; the reply says both.
            said = rate_words(worked.values[item.name], worked.rate_per)
            text += f" (the user's {said}, times {worked.rate_per})"
        parts.append(text)
    payments = _payments(worked)
    if payments != 12:
        parts.append(f"payments {FREQUENCIES[payments].adjective}")
    if "per_year" in product.settings:
        per_year = worked.settings.get("per_year", product.settings["per_year"])
        times = _COMPOUNDING_WORDS[int(per_year)]
        said = "" if "per_year" in worked.settings else " (assumed: the user did not say)"
        parts.append(f"interest compounded {times}{said}")
    return parts


def _payments(worked: Worked) -> int:
    """Times a year the loan is paid (12 for every other product)."""
    return int(worked.settings.get("payments", worked.product.settings.get("payments", 12)))


_NEVER = {
    "loan": "the payment does not cover the interest",
    "card_payoff": "the payment does not cover the interest",
    "goal_time": "the deposits never reach the goal",
}


def _outputs(product: Product, worked: Worked, currency: str = "") -> list[str]:
    parts = []
    for item in product.outputs:
        value = worked.outputs.get(item.name)
        words = item.said or _OUTPUT_WORDS.get(item.name, item.name)
        if item.labelled_by == "payments":
            words = f"{FREQUENCIES[_payments(worked)].adjective} payment"
        if value is None and item.never_key is None:
            continue  # no number here (no month before a goal already reached)
        if value is None:
            parts.append(f"{words}: never, {_NEVER.get(product.family, _NEVER['loan'])}")
            continue
        value += 0.0  # no "-0" for a goal already reached (review of #2878)
        if item.format == "months":
            parts.append(f"{words} {_months_text(value)}")
        else:
            parts.append(f"{words} {money_text(value, currency)}")
    return parts


def standing_block(
    request: MoneyRequest, worked: Worked, others: dict[float, dict[str, float]]
) -> str:
    """The chat's loan for a turn that talks about it: its figures, and at other terms."""
    product = worked.product
    kind = _kind(request)
    lines = [f"{MONEY_STANDING_HEADER}: {kind}.", MONEY_STANDING.format(kind=kind)]
    cash = partial(money_text, currency=request.currency)
    if request.price is not None and request.down is not None:
        lines.append(f"Price {cash(request.price)}; down payment {cash(request.down)}.")
    if request.currency:
        lines.append(f"Currency: {request.currency}.")
    lines.append("Inputs: " + "; ".join(_inputs(product, worked, currency=request.currency)) + ".")
    lines.append("Results: " + "; ".join(_outputs(product, worked, request.currency)) + ".")
    for term, outputs in others.items():
        at = Worked(product, worked.values, (), dict(outputs), worked.settings, worked.rate_per)
        words = _INPUT_WORDS.get(term_name(product) or "", "term")
        lines.append(
            f"With {words} {term:g}: " + "; ".join(_outputs(product, at, request.currency)) + "."
        )
    return "\n".join(lines)
