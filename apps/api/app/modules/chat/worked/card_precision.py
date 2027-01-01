"""The precision a card's value takes from its working and its subject (``card_numbers``)."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

from app.modules.chat.worked.card_working import log_quantity, unrounded, unrounded_each
from app.modules.chat.written_numbers import WRITTEN_NUMBER
from app.services.stem.answer_check import Number, read_verified_value
from app.services.stem.answer_fence import (
    UNCHECKED_ANSWER_MARKER,
    VERIFIED_ANSWER_MARKER,
    answer_header_and_value,
)
from app.services.stem.rounding_rule import Precision
from app.services.stem.school_rounding import round_places

# A temperature in degrees Celsius or Fahrenheit, as a card's unit writes it.
_CELSIUS_UNIT = re.compile(r"°\s*[CF]|\\circ|deg[CF]|celsius|fahrenheit", re.IGNORECASE)
# How the model's own card of a value (its decimal places, its unit) rounds on the turn's
# subject; None for the rule's.
OwnPrecision = Callable[[float, int, str], Precision | None]


def graded_precision(body: str, above: str, checked: Precision) -> Precision | None:
    """The data's figures for a checked card, never more than its working or the card itself
    knows (a card of 0.81 under no unrounded working is no 0.810); None for a card it leaves
    to the rule: the model's own, or a temperature in Celsius, a reading moved by a change
    whose figures are its places (review of #2743; chemistry's rule leaves one too)."""
    headers, _value = answer_header_and_value(body)
    read = read_verified_value(body)
    if VERIFIED_ANSWER_MARKER not in headers or read is None:
        return None
    numbers = [number for number in read.numbers if number.places is not None]
    if not numbers or any(_CELSIUS_UNIT.search(number.unit or "") for number in numbers):
        return None
    each = unrounded_each(numbers, above, read.label)
    figures = min(
        checked.figures
        if _exact_whole(worked or number)
        else no_padding(checked, worked or number).figures
        for number, worked in zip(numbers, each, strict=True)
    )
    return replace(checked, figures=max(figures, 1))


def _exact_whole(number: Number) -> bool:
    """A checked whole number written bare: the rule writes a value it rounded with its places
    ("3.00") and only an exact one bare ("3"), so it knows every figure the data's ask (2.0 L
    at 300 K to 450 K is 3.0 L, live QA 2026-12-05)."""
    return number.places == 0 and number.value.denominator == 1


def own_precision(body: str, above: str, own: OwnPrecision) -> Precision | None:
    """The subject's precision for a model's unchecked card of one value, worked out from the
    working's unrounded value when the card rounds it."""
    headers, value = answer_header_and_value(body)
    read = read_verified_value(body)
    if UNCHECKED_ANSWER_MARKER not in headers or read is None or len(read.numbers) != 1:
        return None
    if len(WRITTEN_NUMBER.findall(value)) > 1:
        return None  # several values, each its own (``_listed_precisions``)
    number = read.numbers[0]
    # A bare 11.78 under "pH = 11.778" is a pH (``card_working.log_quantity``).
    return number_precision(
        number, unrounded(number, above, read.label), own, log_quantity(value, above)
    )


def number_precision(
    number: Number, worked: Number | None, own: OwnPrecision, quantity: str = ""
) -> Precision | None:
    """The subject's precision for one number of a model's unchecked card, each value of a
    card of several its own (0.411 mol and 0.371 mol from 10.0 g, 2026-12-02); never padded
    past the figures its working, or the card, knows: 58.4 g is no 58.40 g (review of #2706)."""
    if number.places is None:
        return None
    known = worked or number
    precision = own(float(known.value), max(number.places, 0), number.unit or quantity)
    return None if precision is None else no_padding(precision, known)


def no_padding(precision: Precision, number: Number) -> Precision:
    """``precision``, showing no more figures or places than ``number`` was written to."""
    places = number.places or 0
    if precision.places >= 0:
        return Precision(places=min(precision.places, max(places, 0)))
    written = len(round_places(number.value, places).as_tuple().digits)
    return Precision(figures=min(precision.figures, max(written, 1)))
