"""Subject-neutral text vocabulary for scalar length, time and mass units: one table each."""

from __future__ import annotations

import re

from app.services.text.number_text import SIGNED_DECIMAL

# The LaTeX of a unit written with a sign rather than letters: a degree of angle, a degree
# Celsius and a percent, spaced from their number as a textbook sets them.
DEGREE_TEX = r"^\circ"
CELSIUS_TEX = r"\,^\circ\mathrm{C}"
PERCENT_TEX = r"\,\%"

LENGTH_UNITS = {
    alias: symbol
    for symbol, aliases in {
        "m": ("m", "meter", "meters", "metre", "metres"),
        "cm": ("cm", "centimeter", "centimeters", "centimetre", "centimetres"),
        "mm": ("mm", "millimeter", "millimeters", "millimetre", "millimetres"),
        "km": ("km", "kms", "kilometer", "kilometers", "kilometre", "kilometres"),
        "ft": ("ft", "foot", "feet"),
        "in": ("in", "inch", "inches"),
        "yd": ("yd", "yard", "yards"),
        "mi": ("mi", "mile", "miles"),
    }.items()
    for alias in aliases
}
TIME_UNITS = {
    alias: symbol
    for symbol, aliases in {
        "s": ("s", "sec", "secs", "second", "seconds"),
        "ms": ("ms", "millisecond", "milliseconds"),
        "min": ("min", "mins", "minute", "minutes"),
        "h": ("h", "hr", "hrs", "hour", "hours"),
        "day": ("day", "days"),
    }.items()
    for alias in aliases
}

MASS_UNITS = {
    alias: symbol
    for symbol, aliases in {
        "kg": ("kg", "kilogram", "kilograms"),
        "g": ("g", "gram", "grams"),
        "mg": ("mg", "milligram", "milligrams"),
        # A tonne; a "ton" is a short ton or a tonne, so no reader takes one (as maths
        # declines it, ``worded_units``).
        "t": ("tonne", "tonnes"),
        "lb": ("lb", "lbs"),
        "oz": ("oz",),
    }.items()
    for alias in aliases
}


def alternation(units: dict[str, str]) -> str:
    """A table's spellings as one regex alternation, longest first ("grams" before "g")."""
    return "|".join(re.escape(alias) for alias in sorted(units, key=len, reverse=True))


QUANTITY_NUMBER = re.compile(SIGNED_DECIMAL)


def unit_after_quantity(text: str, number_end: int) -> tuple[str, int] | None:
    index = number_end
    while index < len(text) and text[index].isspace():
        index += 1
    start = index
    while index < len(text) and text[index].isascii() and text[index].isalpha():
        index += 1
    if index == start:
        return None
    if index < len(text) and (text[index] in "/^" or text[index].isdigit()):
        return None
    return text[start:index], index
