# ruff: noqa: RUF001, RUF002, RUF003 -- the point of this module is ×, ·, Ω and superscripts.
"""How physics shows a number and a unit: one formatter for every answer.

A verified answer is written by the rule every answer card follows
(``services.stem.rounding_rule``, owner 2026-11-18): two decimal places, zeros kept, a small
value three significant figures, in full below 10⁹ and a power of ten only for a huge or
tiny one, never calculator notation, and upright units. A given is echoed with the
figures the user typed (up to six), never rounded to the answer's precision.

Two spellings of the same value: plain text with Unicode symbols for guards,
logs and the web reader (``3.31 × 10⁻¹⁹ J``), and LaTeX for the answer card
and the working (``3.31 \\times 10^{-19}\\,\\mathrm{J}``).
"""

from __future__ import annotations

import math
import re

from app.services.stem.rounding_rule import number_parts
from app.services.stem.school_rounding import round_figures, trim_zeros
from app.services.stem.unit_text import (
    CELSIUS_TEX,
    DEGREE_TEX,
    LENGTH_UNITS,
    MASS_UNITS,
    PERCENT_TEX,
    TIME_UNITS,
)
from app.services.text.glyphs import TO_SUPERSCRIPT

# Figures a worked value and the answer agree to (``working_steps``); an answer itself is
# written by the rule (``figures=None``).
ANSWER_FIGURES = 3
GIVEN_FIGURES = 6
# A value the working reaches on its way to the answer that does not end within the
# givens' six figures: sin 70° is 0.9397, never 0.939693.
WORKING_FIGURES = 4
_SCIENTIFIC_BELOW = 1e-3
_SCIENTIFIC_FROM = 1e5


def _parts(value: float, figures: int | None) -> tuple[str, int | None]:
    """(mantissa, exponent) after rounding half up, exponent None for plain form.

    An answer is written by the one rule every card follows (``services.stem.rounding_rule``:
    two decimal places, zeros kept, in full below 10⁹): physics' own three figures made the
    instant reply's card 66.6 m and the finished one 66.61 m, and a litre answer 49.2 L
    read back as 49.20 L (audit, 2026-11-25). A given or a working value keeps its figures:
    rounding comes first, so 99999.97 is 1 × 10⁵ rather than 100000, and the plain form is
    fixed-point.
    """
    if figures is None:
        return number_parts(value)
    mantissa, exponent = round_figures(value, figures)
    rounded = float(mantissa.scaleb(exponent))
    if rounded != 0 and not _SCIENTIFIC_BELOW <= abs(rounded) < _SCIENTIFIC_FROM:
        return trim_zeros(f"{mantissa:.{figures - 1}f}"), exponent
    decimals = max(figures - 1 - exponent, 0)
    return trim_zeros(f"{rounded:.{decimals}f}"), None


def plain_number(value: float, figures: int | None = None) -> str:
    """``39.6``, ``0.216``, ``3.31 × 10⁻¹⁹``."""
    if not math.isfinite(value):
        return str(value)
    mantissa, exponent = _parts(value, figures)
    if exponent is None:
        return mantissa
    return f"{mantissa} × 10{str(exponent).translate(TO_SUPERSCRIPT)}"


def latex_given(value: float) -> str:
    """A given or a working value with the figures the user wrote, up to six."""
    return latex_number(value, GIVEN_FIGURES)


def latex_working(value: float) -> str:
    """A value the working reaches before the answer: whole when it ends within six
    figures (8372, 0.0025, 1.5 × 10⁻¹¹), else four (0.9397, 304.5, 6.283). The last row is
    the value reached, unrounded (``working_steps``): only the card rounds."""
    if not math.isfinite(value):
        return str(value)
    mantissa, exponent = round_figures(value, GIVEN_FIGURES)
    ends = math.isclose(float(mantissa.scaleb(exponent)), value, rel_tol=1e-9)
    return latex_number(value, GIVEN_FIGURES if ends else WORKING_FIGURES)


def latex_number(value: float, figures: int | None = None) -> str:
    """``39.6``, ``3.31 \\times 10^{-19}``."""
    if not math.isfinite(value):
        return str(value)
    mantissa, exponent = _parts(value, figures)
    if exponent is None:
        return mantissa
    return rf"{mantissa} \times 10^{{{exponent}}}"


# A unit written in words, by its symbol: the shared length, time and mass tables
# (``unit_text``), then the units only physics writes. A unit whose symbol is a word (a
# day) is written as typed: "7.21 days", never "7.21 day".
_WORD_SYMBOLS = frozenset({"day"})
_SPELLED = {
    **{
        spelling: symbol
        for table in (LENGTH_UNITS, TIME_UNITS, MASS_UNITS)
        for spelling, symbol in table.items()
        # A symbol is no spelling of itself: read case-blind, "h" would make a henry (H) an hour.
        if symbol not in _WORD_SYMBOLS and spelling != symbol
    },
    "newtons": "N",
    "newton": "N",
    "joules": "J",
    "joule": "J",
    "watts": "W",
    "watt": "W",
    "volts": "V",
    "volt": "V",
    "amps": "A",
    "amperes": "A",
    "ampere": "A",
    "ohms": "ohm",
    "degrees": "deg",
    "degree": "deg",
    "°": "deg",
    "uC": "µC",
    "uF": "µF",
    "um": "µm",
    "micrometers": "µm",
    "dioptre": "D",
    "dioptres": "D",
    "diopter": "D",
    "diopters": "D",
    "percent": "%",
}
# Solver unit spellings with a symbol of their own.
_PLAIN_SYMBOLS = {"deg": "°", "ohm": "Ω", "degC": "°C", "D": "D", "%": "%", "": ""}
_LATEX_SYMBOLS = {
    "deg": DEGREE_TEX,
    "ohm": r"\,\Omega",
    "degC": CELSIUS_TEX,
    "%": PERCENT_TEX,
    "": "",
}
_POWER = re.compile(r"\^\{?(-?\d+)\}?")
_BARE_POWER = re.compile(r"(?<=[A-Za-zµμΩ])(-?\d)(?![\d.])")

# A unit written in words, by the unit it means: "miles per hour" is mph, and
# "ohm m" is Ω·m. Spelling it back out would print "miles·per·hour".
_WORD_UNIT_SYMBOLS = {
    "pascal * second": "Pa·s",
    "degC": "°C",
    "joule / kilogram / kelvin": "J/(kg·K)",
    "kilogram * meter / second": "kg·m/s",
    "kilogram * meter ** 2": "kg·m²",
    "meter / second ** 2": "m/s²",
    "mile / hour": "mph",
    "newton * meter": "N·m",
    "newton * second": "N·s",
    "ohm * meter": "Ω·m",
    "1 / second": "s⁻¹",
    "1 / kelvin": "K⁻¹",
    "1 / millimeter": "lines/mm",
    "1 / centimeter": "lines/cm",
    "1 / meter": "lines/m",
    "1 / meter ** 3": "m⁻³",
}


def _symbol(unit: str) -> str:
    return _SPELLED.get(unit, _SPELLED.get(unit.lower(), unit)) if unit else unit


def _written_in_words(unit: str) -> str | None:
    """The symbol for a unit written as words ("miles per hour"), if it is one."""
    if " " not in unit.strip():
        return None
    from app.modules.physics.givens import unit_expression

    expression = unit_expression(unit.strip())
    return None if expression is None else _WORD_UNIT_SYMBOLS.get(expression)


def _explicit_powers(unit: str) -> str:
    """``m/s2`` as ``m/s^2``: a power typed bare, in a spelling the unit table reads.

    Only a table spelling: there a digit after a unit letter can only be a power.
    """
    from app.modules.physics.givens import unit_expression

    if unit_expression(unit) is None:
        return unit
    return _BARE_POWER.sub(r"^\1", unit)


def plain_unit(unit: str) -> str:
    """``m/s²``, ``kg·m²``, ``J/(kg·K)``, ``°``, ``Ω``."""
    unit = _symbol(unit)
    if unit in _PLAIN_SYMBOLS:
        return _PLAIN_SYMBOLS[unit]
    words = _written_in_words(unit)
    if words is not None:
        return words
    spelled = _grouped_denominator(_explicit_powers(unit)).replace("*", "·").replace(" ", "·")
    return _POWER.sub(lambda match: match.group(1).translate(TO_SUPERSCRIPT), spelled)


def latex_unit(unit: str) -> str:
    """The unit as it follows a number in LaTeX, leading space included.

    The unit is an upright text run holding the plain spelling (``m/s²``,
    ``µC``): MathText draws a ``\\mathrm`` group as written, so a nested
    command or brace inside it would show raw.
    """
    unit = _symbol(unit)
    if unit in _LATEX_SYMBOLS:
        return _LATEX_SYMBOLS[unit]
    return rf"\,\mathrm{{{plain_unit(unit)}}}"


def _grouped_denominator(unit: str) -> str:
    """``J/kg/K`` reads as ``J/(kg·K)``: a second slash would divide by K twice."""
    head, *rest = unit.split("/")
    if len(rest) < 2:
        return unit
    return f"{head}/({'*'.join(rest)})"


# Pint unit names in catalog dimensions, as their SI symbols.
_SI_SYMBOLS = {
    "meter": "m",
    "second": "s",
    "kilogram": "kg",
    "newton": "N",
    "joule": "J",
    "watt": "W",
    "pascal": "Pa",
    "kelvin": "K",
    "ampere": "A",
    "coulomb": "C",
    "volt": "V",
    "ohm": "ohm",
    "farad": "F",
    "henry": "H",
    "tesla": "T",
    "weber": "Wb",
    "hertz": "Hz",
    "mole": "mol",
    "radian": "rad",
}
# The one catalog dimension that is not SI: a value in rpm is solved in rad/s.
_NON_SI = {"revolution / minute": "radian / second"}


def si_symbol(dimension: str) -> str:
    """``joule / kilogram / kelvin`` as ``J/kg/K``: the SI unit a solver works in."""
    expression = _NON_SI.get(dimension, dimension)
    for name, symbol in _SI_SYMBOLS.items():
        expression = re.sub(rf"\b{name}\b", symbol, expression)
    return expression.replace(" ** ", "^").replace(" / ", "/").replace(" * ", "*")


def plain_quantity(value: float, unit: str, figures: int | None = None) -> str:
    shown_unit = plain_unit(unit)
    if not shown_unit:
        return plain_number(value, figures)
    gap = "" if shown_unit == "°" else " "
    return f"{plain_number(value, figures)}{gap}{shown_unit}"


def latex_quantity(value: float, unit: str, figures: int | None = None) -> str:
    return f"{latex_number(value, figures)}{latex_unit(unit)}"


_NUMBER_IN_TEXT = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w.])")


def given_number(value: float) -> str:
    """A given as the working writes it: plain, to the givens' figures."""
    return plain_number(value, GIVEN_FIGURES)


def plain_numbers_in(text: str) -> str:
    """A note or a scene label with its numbers at answer precision."""
    return _NUMBER_IN_TEXT.sub(lambda match: plain_number(float(match.group())), text)


_E_NOTATION = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)[eE]([-+]?\d+)(?![\w.])")
_LONG_DECIMAL = re.compile(r"(?<![\w.])(-?\d+\.\d{7,})(?![\w.])")


def typeset_numbers(row: str) -> str:
    """A LaTeX row without calculator notation or float noise.

    ``6.6261e-34`` becomes ``6.6261 \\times 10^{-34}``; a decimal that floating
    point stretched past six figures (``0.30000000000000004``) is cut back.
    Integers and the user's own decimals are left as written. A number raised
    to a power keeps its brackets once it is a product: ``7e+06^3`` is
    ``(7 \\times 10^{6})^3``, not a double superscript.
    """

    def scientific(match: re.Match[str]) -> str:
        shown = latex_number(float(match.group(0)), GIVEN_FIGURES)
        raised = match.string.startswith("^", match.end())
        return f"({shown})" if raised and r"\times" in shown else shown

    row = _E_NOTATION.sub(scientific, row)
    return _LONG_DECIMAL.sub(lambda match: latex_number(float(match.group(1)), GIVEN_FIGURES), row)


# One value as ``latex_number`` and ``latex_unit`` print it: "2 \\times 10^{-10}\\,\\mathrm{m}".
_QUANTITY = r"-?\d[\d.]*(?: \\times 10\^\{-?\d+\})?(?:\\,\S+)?"
_CONVERSION_ROW = re.compile(rf"\A[^=]+ = {_QUANTITY} = {_QUANTITY}")


def is_conversion_row(row: str) -> bool:
    """A row ``conversion_row`` wrote: one value restated in another unit, no arithmetic."""
    return _CONVERSION_ROW.fullmatch(row) is not None


_VALUE_ROW = re.compile(rf"\A[^=]+ (?:=|\\approx) {_QUANTITY}")
_NUMBER = re.compile(r"(?P<number>-?\d[\d.]*)(?: \\times 10\^\{(?P<power>-?\d+)\})?")


def is_value_row(row: str) -> bool:
    """``E = 2.16 \\times 10^{7}\\,\\mathrm{J}``: a symbol and its value, no arithmetic left."""
    return _VALUE_ROW.fullmatch(row) is not None


def quantity_number(row: str | None) -> float | None:
    """The first value after the symbol: 0.0492 in ``V = 0.0492\\,\\mathrm{m^3} = 49.2 L``."""
    match = _NUMBER.match(row.split(" = ", 1)[1]) if row and " = " in row else None
    if match is None:
        return None
    try:
        value = float(match.group("number"))
    except ValueError:
        return None
    return value * 10.0 ** int(match.group("power")) if match.group("power") else value


def conversion_row(symbol: str, before: tuple[float, str], after: tuple[float, str]) -> str:
    """The step from the SI value the substitution gives to the unit the answer is shown in.

    "V = 0.0492 m³ = 49.2 L": the working reaches the answer the reply states.
    """
    return (
        f"{symbol} = {latex_number(before[0])}{latex_unit(before[1])} "
        f"= {latex_number(after[0])}{latex_unit(after[1])}"
    )


def latex_factor(numerator: float, denominator: float) -> str:
    """What turns a given into SI, as a student would write it: ``\\times 1000/3600`` for km/h.

    Whole numbers above and below the line stay a fraction, so the hour's 3600 s
    shows; anything else is one factor (``\\times 0.01``, ``\\times 10^{-9}``).
    """

    def whole(value: float) -> bool:
        return value >= 1 and math.isclose(value, round(value), rel_tol=1e-9)

    if denominator != 1 and whole(numerator) and whole(denominator):
        return rf"\times {round(numerator)}/{round(denominator)}"
    factor = latex_given(numerator / denominator)
    # "10^{-9}", not "1 \times 10^{-9}".
    return rf"\times {factor.removeprefix(r'1 \times ')}"
