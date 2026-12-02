# ruff: noqa: RUF001, RUF002, RUF003 -- questions write × and −.
"""How the model's own answer card rounds on a chemistry turn: to the question's data.

The owner's rule for chemistry is the textbook's (2026-11-23): an answer carries the
significant figures of the least precise value the question measured, and a sum or
difference of the givens keeps the fewest decimal places instead (0.34 V and −0.76 V make
1.10 V). A solver's checked card already does (``sig_figs``); a card the model wrote under
its own working followed the two-places rule, so 10.0 g of iron made "14.30 g" of rust,
2.5 mol of calcium carbonate "250.23 g" and 25.0 °C / 745 mmHg a molar mass of "48.90 g/mol"
(chemistry round, 2026-12-02: 21 of 142 replies).

What the question measured is read off its numbers, never its words: a number with a unit
(a temperature in Celsius counts as the kelvin value it becomes, so 25 °C is three
figures), and a unitless constant written as a decimal or in powers of ten (Ka = 1.8 × 10⁻⁵,
Kc = 0.105). A whole number with no unit is a count (a coefficient, a part's number, "group
13") and a percentage a share, so neither limits the answer. A card whose value is a sum
of two or more stated values of one kind, each taken a small whole number or half of
times, keeps their fewest decimal places. A card near a stated value in its own unit
(within half as much again) is that value corrected, so it keeps that value's decimal places
when they show more: a cell potential worked through a logarithm (1.10 V and 0.010 M make
1.16 V, never 1.2 V), a boiling point raised a little. A product's mass far from the mass
given is no such correction (6.20 g of P₄ makes 14.2 g, never 14.21 g).
"""

from __future__ import annotations

import bisect
import itertools
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.modules.chemistry.given_units import CHEMISTRY_UNITS
from app.modules.chemistry.input_text import read_chemistry_text
from app.modules.chemistry.request import EQUATION_RE
from app.modules.chemistry.sig_figs import MAX_FIGURES, MIN_FIGURES, decimals_of, figures_of
from app.services.law_binding.givens import scan_givens
from app.services.rounding_rule import Precision
from app.services.units import CELSIUS_OFFSET_K

# "1.8 × 10^-5", "5.0 x 10^-13", "6.8*10^-4": a constant in powers of ten.
_POWER_OF_TEN = re.compile(
    r"(?<![\w.])(?P<mantissa>[-−]?\d+(?:\.\d+)?)\s*(?:×|x|\*|\\times)\s*10\s*\^\s*\{?(?P<exp>[-−+]?\d+)"
)
_SIGN = str.maketrans({"−": "-"})
# The most values of one kind a sum is looked for among, and the times each may be taken.
_MOST_TERMS = 6
_TIMES = (0.0, 1.0, -1.0, 2.0, -2.0, 3.0, -3.0, 4.0, -4.0, 0.5, -0.5)
_CELSIUS = "°C"
# How near a stated value a card is to be that value corrected: within half as much again.
_NEAR = 2 / 3
_SHARE = "dimensionless"


@dataclass(frozen=True)
class Stated:
    """One measured value of the question: its value, its kind ("" for a unitless
    constant), its significant figures and its decimal places."""

    value: float
    kind: str
    figures: int
    decimals: int
    unit: str = ""


def _celsius_figures(literal: str, value: float) -> int:
    """A Celsius reading's figures are its kelvin value's: 25 °C is 298 K, three."""
    whole = len(str(round(abs(value + CELSIUS_OFFSET_K))))
    return whole + decimals_of(literal)


@lru_cache(maxsize=64)
def stated_values(text: str) -> tuple[Stated, ...]:
    """Every value ``text`` measured, in written order (the module docstring)."""
    read = EQUATION_RE.sub(" ", read_chemistry_text(text)).translate(_SIGN)
    found: list[Stated] = []
    taken: list[tuple[int, int]] = []
    for match in _POWER_OF_TEN.finditer(read):
        mantissa = match["mantissa"]
        value = float(mantissa) * 10 ** int(match["exp"].replace("−", "-"))
        found.append(Stated(value, "", figures_of(mantissa.lstrip("-")), 0))
        taken.append(match.span())
    for given in scan_givens(read, CHEMISTRY_UNITS):
        if any(start <= given.start < end for start, end in taken):
            continue
        literal = read[given.start : given.end].lstrip("+-")
        if given.dimension is None:
            if given.unit or "." not in literal:
                continue  # a count, or a unit the table does not know
            found.append(Stated(given.value, "", figures_of(literal), decimals_of(literal)))
            continue
        if given.dimension == _SHARE:
            continue
        figures = (
            _celsius_figures(literal, given.value)
            if given.unit == _CELSIUS
            else figures_of(literal)
        )
        found.append(
            Stated(given.value, given.dimension, figures, decimals_of(literal), given.unit)
        )
    return tuple(found)


def _sums(values: Sequence[Stated]) -> list[tuple[float, int, int]]:
    """Every sum of ``values`` each taken some of ``_TIMES``: the sum, how many terms it
    has, and the fewest decimal places among them."""
    out: list[tuple[float, int, int]] = []
    for times in itertools.product(_TIMES, repeat=len(values)):
        used = [stated for stated, k in zip(values, times, strict=True) if k]
        total = math.fsum(k * stated.value for stated, k in zip(values, times, strict=True))
        places = min((stated.decimals for stated in used), default=99)
        out.append((total, len(used), places))
    return out


def _sum_places(values: Sequence[Stated], target: float, slack: float) -> int | None:
    """The fewest decimal places of two or more values whose sum is ``target``, met in the
    middle: each half's sums, the second sorted and searched for what the first lacks."""
    half = len(values) // 2
    first, second = _sums(values[:half]), sorted(_sums(values[half:]))
    keys = [total for total, _terms, _places in second]
    best: int | None = None
    for total, terms, places in first:
        at = bisect.bisect_left(keys, target - total - slack)
        while at < len(second) and second[at][0] <= target - total + slack:
            _other, more, fewest = second[at]
            if terms + more >= 2:
                shown = min(places, fewest)
                best = shown if best is None else max(best, shown)
            at += 1
    return best


def _kinds(stated: Iterable[Stated]) -> dict[str, list[Stated]]:
    """The stated values by kind, each with the unitless ones beside it (a list of
    enthalpies "CH₄ −74.8, CO₂ −393.5, H₂O −285.8 kJ/mol" writes the unit once)."""
    stated = list(stated)
    bare = [value for value in stated if not value.kind]
    kinds = {value.kind for value in stated if value.kind}
    groups = {kind: [v for v in stated if v.kind == kind] + bare for kind in kinds}
    return groups or ({"": bare} if bare else {})


def _corrected_places(stated: Iterable[Stated], value: float, unit: str) -> int | None:
    """The fewest decimal places of a stated value in the card's own ``unit`` that the
    card's ``value`` is a correction of: within half as much again of it, same sign."""
    read = CHEMISTRY_UNITS.at(unit, 0) if unit else None
    if read is None or len(read[0]) != len(unit):
        return None
    near = [
        given.decimals
        for given in stated
        if given.unit == read[0]
        and given.value * value > 0
        and _NEAR <= value / given.value <= 1 / _NEAR
    ]
    return min(near, default=None)


def _at_least(value: float, figures: int, places: int | None) -> Precision:
    """``figures`` significant figures, or ``places`` decimal places when they show more."""
    if places is None or value == 0 or not 1e-3 <= abs(value) < 1e9:
        return Precision(figures=figures)
    by_figures = figures - 1 - math.floor(math.log10(abs(value)))
    return Precision(places=places) if places > by_figures else Precision(figures=figures)


def card_precision(question: str, value: float, places: int, unit: str = "") -> Precision | None:
    """The precision a model's card of ``value`` (written to ``places`` decimal places, in
    ``unit``) takes on a chemistry turn asking ``question``; None when the question measured
    nothing."""
    stated = stated_values(question)
    if not stated:
        return None
    slack = 0.5 * 10.0 ** (-places) + 1e-9 * abs(value)
    sums = [
        found
        for values in _kinds(stated).values()
        if 2 <= len(values) <= _MOST_TERMS
        and (found := _sum_places(values, value, slack)) is not None
    ]
    if sums:
        return Precision(places=max(0, max(sums)))
    fewest = min(value.figures for value in stated)
    figures = min(MAX_FIGURES, max(MIN_FIGURES, fewest))
    return _at_least(value, figures, _corrected_places(stated, value, unit))
