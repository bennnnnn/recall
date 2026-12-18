"""How a worked answer's card shows its number: the one rule every card follows
(a chemistry solver's checked card keeps its data's figures, ``card_precision_own``).

The working ends on its value unrounded and the card rounds it once (the owner's rule,
2026-11-13), by ``services.stem.rounding_rule`` (2026-11-18: two decimal places, whole numbers
whole, a power of ten only past 10⁹ or below 0.001), or to the precision the question asks.
A sum of money is exact to the cent as written, and a value in symbols or words is no
number to round. A column vector of numbers rounds each entry by the same rule
(``services.stem.column_vector``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.services.stem.column_vector import round_column
from app.services.stem.rounding_rule import (
    RULE,
    WORKING_FIGURES,
    Precision,
    for_card,
    number_latex,
)
from app.services.stem.school_rounding import MOST_DIGITS, round_figures, trim_zeros

if TYPE_CHECKING:
    from app.modules.chat.worked.worked_solution import Answer

# A number written plainly: "29.008", "-4", "0.31".
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
# A pH, pOH or pK: its decimals are the figures of the concentration it came from.
_LOGARITHM = re.compile(r"^\s*(?:\\mathrm\{)?p(?:H|OH|K[ab]?)\b")
# A note that only names a precision: "to 2 s.f.", "3 d.p.", "to 3 significant figures".
_PRECISION_NOTE = re.compile(
    r"^\s*(?:to\s+)?\d+\s*(?:s\.?\s*f\.?|d\.?\s*p\.?|significant\s+figures?|decimal\s+places?)\s*$",
    re.IGNORECASE,
)


def card_answer(answer: Answer, asked: Precision = RULE) -> Answer:
    """``answer`` with its value by the rule, or to the precision the question asks of it
    (``asked``, ``rounding_rule.rounding_asked``, held to this card by ``for_card``: "to the
    nearest degree" rounds an angle, never the height beside it). A note that only named a
    precision the question did not ask goes: the card shows the rule's."""
    shown = answer.value.strip()
    if _kept_as_written(answer):
        return answer
    precision = for_card(asked, f"{shown} {answer.unit or ''}")
    figures, places = precision.figures, precision.places
    if figures > MOST_DIGITS or places > MOST_DIGITS:
        return answer  # "to 30 d.p.": no precision a card keeps, the value as written
    if _NUMBER.fullmatch(shown):
        value = number_latex(float(shown), precision)
    else:
        # A column vector's entries, each by the rule: (-50.0, 0.333333) is (-50, 0.33).
        column = round_column(shown, lambda entry: number_latex(entry, precision))
        if column is None:
            return answer
        value = column
    # A note naming a precision the question did not ask is no longer true of the card.
    unasked = figures <= 0 and places < 0
    note = "" if unasked and _PRECISION_NOTE.match(answer.note or "") else answer.note
    return answer.model_copy(update={"value": value, "note": note})


def _kept_as_written(answer: Answer) -> bool:
    """A value no card rounds: a sum of money is exact to the cent ($12.34 is never $12.3,
    nor 12.344 a working carries), and a pH's decimals are its concentration's figures."""
    from app.services.subjects.registry import MONEY

    return MONEY.names_currency(answer.unit or "") or bool(_LOGARITHM.match(answer.symbol or ""))


# The value a line of working ends on, after its last "=" or "≈": "31.416\\,\\text{rad/s}".
# The last relation's value, never an earlier one's: "= 0.40 \\times 31.416 \\approx 12.566"
# ends on 12.566 (review of #2679).
_ENDS_ON = re.compile(
    r"(?:=|\\approx|≈)\s*(?P<number>-?\d+(?:\.\d+)?)(?P<rest>(?:(?!\\approx)[^=≈])*)$"
)
# A unit set upright: "\\text{rad/s}" and "\\mathrm{rad/s}" write one unit.
_UPRIGHT = re.compile(r"\\(?:text|mathrm|rm)\{([^{}]*)\}")


def finer_answer(answer: Answer, working: Sequence[str]) -> Answer:
    """``answer`` with the value its working's last line ends on, when that line writes the
    same value more finely: the card rounds the working's value once (the owner's rule,
    2026-11-13), never pads the answer's own rounding with zeros. "ω ≈ 31.416 rad/s" over an
    answer of 31.4 was carded 31.40 rad/s for 31.42, and "T = 5547.1 s" over 92.5 min 92.50
    for 92.45 (physics QA round, 2026-12-01). Only a plain number, a line whose unit is read
    as the answer's or converts to it for certain, and a value the answer's own places
    round it to: anything else, and what no card rounds (``_kept_as_written``), is left as
    written."""
    from app.modules.chat.worked.working_numbers import shown_number
    from app.modules.chat.worked.working_units import converted, quantity_unit, unit_after

    if _kept_as_written(answer):
        return answer  # money and a pH keep their own figures (review of #2679)
    shown = answer.value.strip()
    # A whole number is no rounding to undo: a count (5 buses for 4.6) stays whole.
    rounded = shown_number(shown) if _NUMBER.fullmatch(shown) and "." in shown else None
    ends = _ENDS_ON.search(working[-1].strip().strip("$")) if working else None
    if rounded is None or ends is None:
        return answer
    value = float(ends["number"])
    written = ends["number"]  # the line's own figures, when it is in the card's unit
    line_unit, card_unit = unit_after(ends["number"] + ends["rest"]), _unit_text(answer.unit)
    if _UPRIGHT.sub(r"\1", line_unit) != _UPRIGHT.sub(r"\1", card_unit):
        line, card = quantity_unit(line_unit), quantity_unit(card_unit)
        found = converted(value, line, card) if line is not None and card is not None else None
        if found is None:
            return answer
        value, written = found, _figures(found, ends["number"])
    if abs(value - rounded[0]) > rounded[1] * (1 + 1e-9) or value == rounded[0]:
        return answer
    return answer.model_copy(update={"value": written})


def _unit_text(unit: str) -> str:
    """An answer's unit as ``unit_after`` reads a line's."""
    from app.modules.chat.worked.working_units import unit_after

    return unit_after(f"1\\,\\mathrm{{{unit.strip()}}}") if unit.strip() else ""


def _figures(value: float, line: str) -> str:
    """A converted value to the figures its line of working wrote (``WORKING_FIGURES`` at
    least), half up, never a digit before the point cut (``rounding_rule.working_figures``;
    review of #2679: 45678.27 J was 45678.3)."""
    if value == 0:
        return "0"
    figures = len(line.lstrip("-").replace(".", "").lstrip("0"))
    kept = max(WORKING_FIGURES, figures, len(str(int(abs(value)))))
    mantissa, exponent = round_figures(value, kept)
    return trim_zeros(format(mantissa.scaleb(exponent), "f"))
