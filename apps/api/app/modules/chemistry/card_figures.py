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
times, keeps their fewest decimal places, though never under two figures
(``rounding_rule.sum_places``), and a card that is one of the givens is no sum: it
keeps that given's every digit (``_given_places``); the terms
are values the question writes in the card's own unit (a list may write it once, at its
end), never a constant in powers of ten.
"1 mol" or "1 atm" defines the amount it speaks of and limits nothing, and a card in °C,
a reading moved by a change, keeps its places by the one rule. A card near a stated value
in its own unit (within a tenth of it) is that value corrected, so it keeps that
value's decimal places when they show more: a cell potential worked through a logarithm
(1.10 V and 0.010 M make 1.16 V, never 1.2 V). A product's mass far from the mass given is
no such correction (6.20 g of P₄ makes 14.2 g, never 14.21 g).
"""

from __future__ import annotations

import bisect
import itertools
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.modules.chemistry.formula_patterns import EQUATION_RE
from app.modules.chemistry.given_units import CHEMISTRY_UNITS
from app.modules.chemistry.input_text import read_chemistry_text
from app.modules.chemistry.sig_figs import (
    figures_of,
    places_of,
)
from app.services.law_binding.givens import scan_givens
from app.services.law_binding.labels import said_as_a_change
from app.services.stem.rounding_rule import (
    GRADED_LEAST_FIGURES,
    LOG_QUANTITY,
    Precision,
    full_places,
    graded_figures,
    kelvin_figures,
    sum_places,
)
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
_TEMPERATURE = "[temperature]^1"
# A temperature in kelvin is read as written; any other ("25 °C", "25 degrees C") is Celsius.
_KELVIN = frozenset({"K", "kelvin", "kelvins"})
# A sum that cancels down to under a twentieth of its largest term is a coincidence of the
# numbers ("5.22 + 4 x 24.9 - 100" for 4.82 g), never the question's sum (review of #2706).
_LEAST_SHARE = 0.05
_ONE = "1"
# The places of a sum that no value limits.
_NO_PLACES = 99
# An energy, whose molar value a reaction's sum takes.
_ENERGIES = ("kJ", "J", "kcal", "cal")
_VOLTS = ("V", "volt", "volts")
# A pH, pOH or pK just before a value: a logarithm, whose places are its precision.
_LOGARITHM = re.compile(r"\bp(?:H|OH|K[ab]?)\s*(?:=|of|is)?\s*$")
_MOST_EXPONENT = 300
# How near a stated value a card is to be that value corrected by a small term (a Nernst
# potential's logarithm): within a tenth of it. A gas compressed from 2.0 L to 1.5 L moves
# its pressure by a third, no correction (review of #2706).
_NEAR = 0.9
_SHARE = "dimensionless"


# A value named as a change before it: "ΔT = 6.5 °C", "a ΔT of 6.5 °C".
# How far before a temperature its words are read for a change: "rises by", "ΔT =".
_CHANGE_WORDS = 40
# Possessive: every run gives nothing back, so no tail of spaces backtracks (CI's ReDoS check).
_DELTA_NAMED = re.compile(r"(?:Δ|\\Delta)\s*+\w*+\s*+(?:(?:=|:|of|is)\s*+)?$")


def _a_change(before: str) -> bool:
    """A temperature said as a change, a rise of so many degrees ("rises by 6.5 °C", "ΔT =
    6.5 °C"): its own figures, never a kelvin reading's, since a change of 6.5 °C is 6.5 K
    and adding 273.15 to it means nothing (chemistry round 2, 2026-12-02)."""
    return said_as_a_change(before.lower()) or _DELTA_NAMED.search(before) is not None


@dataclass(frozen=True)
class Stated:
    """One measured value of the question: its value, its significant figures, its decimal
    places, its unit ("" for a unitless constant) and whether it is a temperature's reading."""

    value: float
    figures: int
    decimals: int
    unit: str = ""
    reading: bool = False


# A sentence's end: a unit written after it is no list's shared unit.
_SENTENCE_END = re.compile(r"[.?!;:](?:\s|$)")


def _shared_units(read: str, found: list[tuple[int, Stated]]) -> list[Stated]:
    """Each unitless decimal in a list that writes its unit once at the end ("CH₄ −74.8,
    CO₂ −393.5, H₂O −285.8 kJ/mol") takes that unit: the next stated value's with one,
    when only unitless decimals stand between them in the same sentence."""
    out: list[Stated] = []
    ordered = sorted(found, key=lambda item: item[0])
    for index, (at, stated) in enumerate(ordered):
        if stated.unit:
            out.append(stated)
            continue
        later = next(((where, other) for where, other in ordered[index + 1 :] if other.unit), None)
        shared = (
            later is not None
            and _SENTENCE_END.search(read, at, later[0]) is None
            and all(not other.unit for where, other in ordered[index + 1 :] if where < later[0])
        )
        out.append(
            Stated(stated.value, stated.figures, stated.decimals, later[1].unit)
            if shared and later is not None
            else stated
        )
    return out


@lru_cache(maxsize=64)
def stated_values(text: str) -> tuple[Stated, ...]:
    """Every value ``text`` measured, in written order (the module docstring)."""
    read = EQUATION_RE.sub(" ", read_chemistry_text(text)).translate(_SIGN)
    found: list[tuple[int, Stated]] = []
    changes: list[tuple[int, Stated]] = []  # temperatures said as a change (``_a_change``)
    readings = False  # a temperature stated as a reading
    constants: list[tuple[int, Stated]] = []
    taken: list[tuple[int, int]] = []
    for match in _POWER_OF_TEN.finditer(read):
        mantissa, exponent = match["mantissa"], int(match["exp"].replace("−", "-"))
        if abs(exponent) > _MOST_EXPONENT:
            continue  # past a float's range: no constant a school question writes
        value = float(mantissa) * 10.0**exponent
        # A constant in powers of ten limits the figures but is no term of a sum.
        constants.append((match.start(), Stated(value, figures_of(mantissa.lstrip("-")), 0)))
        taken.append(match.span())
    for given in scan_givens(read, CHEMISTRY_UNITS):
        if any(start <= given.start < end for start, end in taken):
            continue
        literal = read[given.start : given.end].lstrip("+-")
        if given.dimension is None:
            if given.unit or "." not in literal or _LOGARITHM.search(read, 0, given.start):
                continue  # a count, a unit the table does not know, or a pH's decimals
            found.append(
                (given.start, Stated(given.value, figures_of(literal), places_of(literal)))
            )
            continue
        if given.dimension == _SHARE or literal == _ONE:
            continue  # a share, or one of a unit ("for 1 mol"), which defines, never measures
        temperature = given.dimension == _TEMPERATURE
        celsius = temperature and given.unit not in _KELVIN
        change = celsius and _a_change(read[max(0, given.start - _CHANGE_WORDS) : given.start])
        figures = (
            kelvin_figures(given.value + CELSIUS_OFFSET_K, literal)
            if celsius and not change
            else figures_of(literal)
        )
        stated = Stated(
            given.value, figures, places_of(literal), given.unit, temperature and not change
        )
        (changes if change else found).append((given.start, stated))
        readings = readings or (temperature and not change)
    # A change in Celsius limits by its own figures only where no reading is stated (q =
    # mcΔT); beside one (25.0 °C heated by 50 °C) it may be added to it, and a sum keeps the
    # reading's places, not the change's figures, so it limits nothing. A change in kelvin
    # was never a Celsius reading, and counts as written.
    if not readings:
        found = sorted([*found, *changes], key=lambda item: item[0])
    return tuple(_shared_units(read, found)) + tuple(stated for _at, stated in constants)


def _sums(values: Sequence[Stated]) -> list[tuple[float, int, int, float]]:
    """Every sum of ``values`` each taken some of ``_TIMES``: the sum, how many terms it
    has that are not zero, the fewest decimal places among them and its largest term."""
    out: list[tuple[float, int, int, float]] = []
    for times in itertools.product(_TIMES, repeat=len(values)):
        used = [(stated, k) for stated, k in zip(values, times, strict=True) if k]
        total = math.fsum(k * stated.value for stated, k in used)
        # An exact zero (an element's 0 kJ/mol) limits no sum.
        places = min((stated.decimals for stated, _k in used if stated.value), default=_NO_PLACES)
        largest = max((abs(k * stated.value) for stated, k in used), default=0.0)
        out.append((total, sum(1 for stated, _k in used if stated.value), places, largest))
    return out


def _sum_places(
    values: Sequence[Stated], target: float, slack: float, least_terms: int
) -> int | None:
    """The fewest decimal places of ``least_terms`` or more values, none of them zero, whose
    sum is ``target``, met in the middle: each half's sums, the second sorted and searched
    for what the first lacks."""
    half = len(values) // 2
    first, second = _sums(values[:half]), sorted(_sums(values[half:]))
    keys = [total for total, _terms, _places, _largest in second]
    best: int | None = None
    for total, terms, places, largest in first:
        at = bisect.bisect_left(keys, target - total - slack)
        while at < len(second) and second[at][0] <= target - total + slack:
            _other, more, fewest, larger = second[at]
            if terms + more >= least_terms and abs(target) >= _LEAST_SHARE * max(largest, larger):
                shown = min(places, fewest)
                best = shown if best is None else max(best, shown)
            at += 1
    return best


def _given_places(value: float, typed: int, terms: Sequence[Stated]) -> int:
    """The places of a card that is one of several givens in its unit (all 0.15 mol of the
    limiting reagent reacts), typed to ``typed`` places: its every digit, and two figures if
    it was typed with them, but no more zeros than the least precise of ``terms`` has. 3.000
    mol beside 1.5 mol is 3.0 mol. No sum is asked: 3 x 0.2 - 3 x 0.15 is 0.15 too, and its
    one place made the card 0.2 mol."""
    if value == 0:
        return typed
    fewest = min(given.decimals for given in terms)
    two_figures = GRADED_LEAST_FIGURES - 1 - math.floor(math.log10(abs(value)))
    return full_places(value, min(max(fewest, two_figures), typed), typed)


def _in_unit(unit: str) -> str | None:
    """The unit table's spelling of a card's ``unit``; None for one it does not read whole."""
    read = CHEMISTRY_UNITS.at(unit, 0) if unit else None
    return read[0] if read is not None and len(read[0]) == len(unit) else None


def _exact_zero(given: Stated) -> bool:
    return given.value == 0 and (_per_reaction(given.unit) in _ENERGIES or given.unit in _VOLTS)


def _per_reaction(unit: str) -> str:
    """An enthalpy's unit as a sum of them reads it: Hess's law takes kJ/mol of each
    species, times its coefficient, to the reaction's kJ. Any other unit is itself: a molar
    mass in g/mol is no mass in g."""
    energy = unit.removesuffix("/mol")
    return energy if energy in _ENERGIES else unit


def _corrected_places(stated: Iterable[Stated], value: float, unit: str) -> int | None:
    """The fewest decimal places of a stated value in the card's own ``unit`` that the
    card's ``value`` is a correction of: within a tenth of it, same sign."""
    spelled = _in_unit(unit)
    if spelled is None:
        return None
    near = [
        given.decimals
        for given in stated
        if given.unit == spelled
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


# A log the question writes: "pH 3.20", "a pOH of 3.20", "pKa = 4.76".
# A log the question types: "a pH of 2.77", "pKw = 14". Only a number nothing measures: one
# a unit, a letter or a power of ten follows ("pH of 500 mL of 0.0025 M HCl") is an amount
# the log is of (review of #3116).
_TYPED_LOG = re.compile(
    rf"\b(?:{LOG_QUANTITY.pattern})\s*(?:=|of|is|:)?\s*(\d+(?:\.\d+)?)(?!\.?\d)"
    r"(?![ \t]*(?:[A-Za-zµ%×*^]|\\times))"
)


def _log_places(question: str) -> Precision | None:
    """A log-scale card's precision (``unit`` a pH, a pOH, a pK): decimal places, as many as
    a log the question writes with a decimal point has, or as many as its other data's
    significant figures (the rule a chemistry class writes: [OH-] = 6.0 x 10^-3 gives pH
    11.78, never 12); None when the question writes no data. A whole log ("pKw = 14", "pH +
    pOH = 14") is a constant, no reading: it sets no places, and is no data."""
    typed = [found.group(1) for found in _TYPED_LOG.finditer(question)]
    logs = {float(found) for found in typed}
    places = [len(found.partition(".")[2]) for found in typed if "." in found]
    figures = [given.figures for given in stated_values(question) if given.value not in logs]
    if figures:
        places.append(graded_figures(min(figures)))
    return Precision(places=min(places)) if places else None


def card_precision(question: str, value: float, places: int, unit: str = "") -> Precision | None:
    """The precision a model's card of ``value`` (written to ``places`` decimal places, in
    ``unit``) takes on a chemistry turn asking ``question``; None when the question measured
    nothing."""
    if LOG_QUANTITY.fullmatch(unit):
        return _log_places(question)
    stated = stated_values(question)
    if not stated or unit == _CELSIUS:
        # A temperature in Celsius is a reading moved by a change (a boiling point raised
        # 0.256 °C from water's 100 °C): it keeps its places, by the one rule.
        return None
    slack = 0.5 * 10.0 ** (-places) + 1e-9 * abs(value)
    spelled = _in_unit(unit)
    # An element's 0 kJ/mol and the hydrogen electrode's 0 V are exact: they limit nothing.
    measured = [given for given in stated if not _exact_zero(given)] or list(stated)
    zeros = len(measured) < len(stated)
    # The terms of a sum are values in the card's own unit, each written in it.
    terms = [
        given
        for given in measured
        if spelled is not None and _per_reaction(given.unit) == _per_reaction(spelled)
    ]
    # One enthalpy beside the elements' zeros is a whole sum (2 x -285.8 - 0), at a stated
    # temperature too, when nothing else was measured that could have multiplied it.
    least = 1 if zeros and all(given in terms or given.reading for given in measured) else 2
    if len(terms) >= least:
        itself = [t.decimals for t in terms if math.isclose(t.value, value, rel_tol=1e-9)]
        if itself:
            return Precision(places=_given_places(value, min(itself), terms))
    if least <= len(terms) <= _MOST_TERMS:
        found = _sum_places(terms, value, slack, least)
        if found is not None:
            return Precision(places=sum_places(value, max(0, found)))
    figures = graded_figures(min(given.figures for given in measured))
    return _at_least(value, figures, _corrected_places(stated, value, unit))
