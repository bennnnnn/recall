# ruff: noqa: RUF003 -- users type × and a true minus sign.
"""Shared text helpers for the chemistry extractors: numbers, units, asked quantities."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.chemistry.equations import balance_equation
from app.modules.chemistry.formula_patterns import CHEMICAL_FORMULA, EQUATION_RE, FORMULA_END
from app.modules.chemistry.quantity import to_atm, to_kelvin
from app.modules.chemistry.species import as_written, counts_in_mass_action
from app.modules.chemistry.species_facts import names_substance
from app.modules.chemistry.species_words import substance_mentions, with_formulas
from app.services.text.number_text import TEXT_NUMBER

# The extractors' short name for the shared running-text number.
_N = TEXT_NUMBER


# "ms" only in lower case: "Ms^-1" is molar seconds, never milliseconds (review of #3138).
TIME_UNIT_PATTERN = (
    r"(?:milliseconds?|(?-i:msecs?|ms)|seconds?|minutes?|hours?|days?|years?|secs?|mins?|hrs?|"
    r"yrs?|h|d|s)"
)
# unit word -> (label used in answers, seconds per unit)
TIME_UNITS: dict[str, tuple[str, float]] = {
    "ms": ("ms", 0.001),
    "msec": ("ms", 0.001),
    "msecs": ("ms", 0.001),
    "millisecond": ("ms", 0.001),
    "milliseconds": ("ms", 0.001),
    "s": ("s", 1),
    "sec": ("s", 1),
    "secs": ("s", 1),
    "second": ("s", 1),
    "seconds": ("s", 1),
    "min": ("min", 60),
    "minute": ("min", 60),
    "minutes": ("min", 60),
    "mins": ("min", 60),
    "h": ("h", 3600),
    "hr": ("h", 3600),
    "hrs": ("h", 3600),
    "hour": ("h", 3600),
    "hours": ("h", 3600),
    "d": ("days", 86400),
    "day": ("days", 86400),
    "days": ("days", 86400),
    "yr": ("years", 31557600),
    "yrs": ("years", 31557600),
    "year": ("years", 31557600),
    "years": ("years", 31557600),
}
# A trailing concentration unit means k belongs to another order ("M^-1 s^-1").
_FOREIGN_RATE_UNIT = re.compile(r"\s*(?:M\b|L\b|mol\b|/)")


def rate_constant(text: str, label: str = "k") -> tuple[float, str | None] | None:
    """``k = 0.05 min^-1`` as ``(0.05, "min")``; the unit is ``None`` when none is written.

    ``k`` may also be written "the rate constant is", and ``s^-1`` as ``1/s``.
    ``None`` when the label is absent or its unit is one this reader does not understand.
    """
    # "the rate constant of a first-order reaction is 0.0450 s^-1" names whose constant it is.
    name = (
        rf"(?-i:{label})"
        if label != "k"
        else r"(?:(?-i:k)|rate\s+constant(?:\s+(?:of|for)\s+(?:the\s+|a\s+|an\s+|this\s+)?"
        r"[A-Za-z][\w-]*(?:\s+[A-Za-z][\w-]*){0,3})?)"
    )
    match = re.search(
        rf"\b{name}\s*(?:=|is)\s*({_N})\s*(?:"
        rf"(?P<unit>{TIME_UNIT_PATTERN})\s*(?:\^\s*-\s*1|⁻¹)"
        rf"|(?:1\s*)?/\s*(?P<per>{TIME_UNIT_PATTERN})\b)?",
        text,
        re.IGNORECASE,
    )
    if match is None:
        return None
    word = match.group("unit") or match.group("per")
    if word is None:
        if _FOREIGN_RATE_UNIT.match(text[match.end() :]):
            return None
        return float(match.group(1)), None
    return float(match.group(1)), TIME_UNITS[word.lower()][0]


# k's own unit: what follows its number up to the clause's end ("k = 0.54 M^-1 s^-1 and
# [A]0 = …", "k = 0.20 L mol⁻¹ min⁻¹. What …"), never a time the rest of the line names.
_K_UNIT = re.compile(
    rf"\bk\s*=\s*{_N}(?P<unit>[^,;?\n]*?)"
    r"(?=[,;?\n]|\.(?:\s|$)|\s+(?:and|with|at|for|when|if|in|after|over|during|within)\b|$)",
    re.IGNORECASE,
)
# What follows k's number up to the next comma or sentence end: the clause k's unit may be
# written anywhere in ("k = 1.2 in M^-1 min^-1, t = 20 s"); "0.80" is no sentence end.
_K_CLAUSE = re.compile(rf"\bk\s*=\s*{_N}(?P<clause>(?:[^,;.]|\.(?=\d))*)", re.IGNORECASE)
# Up to the next comma, across sentences: where a conflict of k's time with t's may be
# written ("k = 0.50. The unit of k is M^-1 min^-1. If t = 20 s").
_K_REACH = re.compile(rf"\bk\s*=\s*{_N}(?P<clause>[^,;]*)", re.IGNORECASE)
# A time word stands alone: the H of "H2O" or the D of "D2O" is no hour or day.
_TIME_WORD = re.compile(rf"(?<![A-Za-z])({TIME_UNIT_PATTERN})(?![A-Za-z0-9])", re.IGNORECASE)
# A unit the answer is asked in: "half-life in minutes", "give your answer in seconds",
# "how many seconds", "(seconds)". Never "in H2O" (hours) or "in D2O" (days).
_ASKED_TIME = re.compile(
    rf"\b(?:in|how\s+many)\s+({TIME_UNIT_PATTERN})(?![A-Za-z0-9])"
    rf"|\(\s*(?:in\s+)?({TIME_UNIT_PATTERN})\s*\)",
    re.IGNORECASE,
)


def _time_units(text: str) -> set[str]:
    return {TIME_UNITS[word.group(1).lower()][0] for word in _TIME_WORD.finditer(text)}


def k_time_unit(text: str) -> str | None:
    """The time unit k's own unit names, normalised ("M^-1 s^-1" is "s", "1/(M·min)" is
    "min"); ``None`` when k names none, or when its clause names another time the unit's
    own words do not ("k = 1.2 in M^-1 min^-1": whose time is not read, review)."""
    match = _K_UNIT.search(text)
    clause = _K_CLAUSE.search(text)
    if match is None or clause is None:
        return None
    own = _TIME_WORD.search(match.group("unit"))
    if own is None or _time_units(clause.group("clause")) - _time_units(match.group("unit")):
        return None
    return TIME_UNITS[own.group(1).lower()][0]


def k_time_unit_conflict(text: str) -> bool:
    """True when k's clause, up to the next comma, names a time unit other than seconds: k
    per minute cannot be combined with t in seconds unchecked. Its whole clause, not only its
    unit's own words: "k = 1.2 in M^-1 min^-1, t = 20 s" (review)."""
    match = _K_REACH.search(text)
    return match is not None and bool(_time_units(match.group("clause")) - {"s"})


def asked_time_units(text: str) -> set[str]:
    """The time units the answer is asked in, normalised, outside k's own unit."""
    match = _K_UNIT.search(text)
    rest = text if match is None else text[: match.start()] + " " + text[match.end() :]
    return {
        TIME_UNITS[(asked.group(1) or asked.group(2)).lower()][0]
        for asked in _ASKED_TIME.finditer(rest)
    }


def k_time_unread(text: str) -> bool:
    """True when k's clause names a time but its own unit did not say which is k's: no
    unit can be given to a half-life then (review of #3138)."""
    clause = _K_CLAUSE.search(text)
    return (
        clause is not None
        and bool(_time_units(clause.group("clause")))
        and (k_time_unit(text) is None)
    )


def temperature_kelvin(text: str, label: str = "T") -> float | bool | None:
    """``T = 310 K`` or ``T = 37 °C`` in kelvin.

    ``None`` when there is no such label; ``False`` when a value is written without a
    usable unit, so the caller declines instead of assuming 25 °C or kelvin.
    """
    labelled = re.search(rf"\b(?-i:{label})\s*=\s*{_N}", text)
    if labelled is None:
        return None
    match = re.compile(
        rf"\b(?-i:{label})\s*=\s*({_N})\s*({_TEMPERATURE_UNIT})(?![A-Za-z])", re.IGNORECASE
    ).search(text)
    if match is None:
        return False
    return to_kelvin(float(match.group(1)), "celsius" if _celsius(match.group(2)) else "kelvin")


def timed(text: str, label: str) -> tuple[float, str] | None:
    """``t = 10 s`` / ``half-life 2 h`` as ``(10.0, "s")``; ``None`` without a time unit."""
    match = re.search(
        rf"{label}\s*(?:=|of|is)?\s*({_N})\s*({TIME_UNIT_PATTERN})\b", text, re.IGNORECASE
    )
    if match is None:
        return None
    return float(match.group(1)), TIME_UNITS[match.group(2).lower()][0]


def seconds_per(label: str) -> float:
    return next(scale for unit, scale in TIME_UNITS.values() if unit == label)


def _search(pattern: str, text: str, flags: int = re.IGNORECASE) -> float | None:
    match = re.search(pattern, text, flags)
    return float(match.group(1)) if match else None


def _floats(**values: float | None) -> dict[str, float] | None:
    """Return the mapping only when every value was found."""
    cleaned = {key: value for key, value in values.items() if value is not None}
    if len(cleaned) != len(values):
        return None
    return cleaned


def _equation(text: str) -> str | None:
    match = EQUATION_RE.search(text)
    return match.group(1).strip() if match else None


@dataclass(frozen=True)
class AskedQuantity:
    """What the question asks for: ``unit`` is g/mol/L/particles/atoms, ``species`` a formula.

    A unit no reader answers in (mL, kg, a cup) is kept as written, so each one declines it.
    """

    unit: str | None
    species: str | None
    # The ask names something with no formula: "moles of oxygen atoms", "moles of the
    # oxidizer". It is none of the equation's species, never its sole product.
    other: bool = False


_UNIT_WORDS = {
    "mole": "mol",
    "moles": "mol",
    "mol": "mol",
    "amount": "mol",
    "gram": "g",
    "grams": "g",
    "g": "g",
    "l": "L",
    "mass": "g",
    "liter": "L",
    "liters": "L",
    "litre": "L",
    "litres": "L",
    "volume": "L",
    "molecules": "particles",
    "particles": "particles",
    # Atoms are not molecules: "atoms of O2" is twice the count of O2.
    "atoms": "atoms",
}
# A unit written after the substance: "How many H2O molecules", "how much H2O in liters".
_UNIT_AFTER = (
    r"(?:\s+(?:in\s+)?(?P<after>molecules|particles|atoms|moles?|mol|grams?|liters?|litres?|"
    r"milli(?:liters?|litres?)|mL|kilograms?|kg|milligrams?|mg|cups?|ounces?|oz|pounds?|lbs?)"
    r"(?![A-Za-z]))?"
)
# "of" and a word that is no formula after an asked unit ("moles of oxygen atoms"); the
# product named as such ("grams of the product") is the sole product's.
_OF_A_NAME = re.compile(r"\s+of\s+(?:the\s+|an?\s+)?+(?!products?\b)[A-Za-z]", re.IGNORECASE)
_ASKED = re.compile(
    r"\b(?:how\s+(?:many|much)|what(?:\s+is)?(?:\s+the)?|find|calculate|determine)\s+"
    r"(?:the\s+)?"
    # A unit's symbol asks it as its word does: "how many mol O2" asks O2's moles (QA,
    # 2026-12-17: read as no ask, the sole product H2O was answered).
    r"(?:(?P<unit>moles?|mol|amount|grams?|g|mass|liters?|litres?|L|volume|molecules|particles"
    r"|atoms)"
    rf"\s+(?:of\s+)?)?(?:(?P<species>{CHEMICAL_FORMULA}){FORMULA_END}{_UNIT_AFTER})?",
    re.IGNORECASE,
)


def asked_quantity(text: str) -> AskedQuantity | None:
    """Read the requested quantity from the question head, not from the given amounts.

    "How many moles of H2O from 10 grams of H2" asks for moles; the word "grams"
    belongs to the given. "How many H2O molecules" asks for particles. ``None`` when no
    question head names anything.
    """
    for match in _ASKED.finditer(text):
        unit_word = match.group("unit")
        species = match.group("species")
        if unit_word is None and species is None:
            continue
        unit = _UNIT_WORDS[unit_word.lower()] if unit_word else None
        if species is None and unit_word is not None and _OF_A_NAME.match(text, match.end("unit")):
            return AskedQuantity(unit, None, other=True)
        after = match.group("after")
        if after is not None:
            written = _UNIT_WORDS.get(after.lower(), after.lower())
            if unit is not None and unit != written:
                # "how many grams of H2O molecules": two units, no one ask.
                return AskedQuantity("unread", species)
            unit = written
        return AskedQuantity(unit, species)
    return None


# How a stated amount writes its unit, by the unit the solvers use.
_AMOUNT_UNITS = {"g": r"g(?:rams?)?", "mol": r"mol(?:e|es)?"}


# A substance named in words with its formula in brackets after it: "methane (CH4)", "sodium
# chloride (NaCl)", "oxygen (O2)". The formula is what the amount is of, when the words are
# its school name (``species_facts.names_substance``): "10.0 g of zinc with acid (HCl)" is
# zinc, not HCl, and a formula's own group ("7.4 g of Ca(OH)2") is no name (reviews of #2976).
_NAME_WORD = r"[a-z][a-z-]*+"
_NAMED_AS = (
    rf"(?:(?P<name>(?-i:{_NAME_WORD}(?:\s{_NAME_WORD}){{0,2}}))\s\(\s?"
    rf"(?={CHEMICAL_FORMULA}\s?\)))?"
)


def amount_matches(text: str, unit: str) -> list[re.Match[str]]:
    """Each amount ``text`` states in ``unit`` ("g" or "mol"), in order: its ``amount`` and
    its ``formula`` ("4.0 g of H2", "2.0 mol O2", "12.0 g of methane (CH4)": a practice
    card's methane was no amount, and its wrong key stood, 2026-12-09)."""
    found = re.finditer(
        rf"(?P<amount>{_N})\s*{_AMOUNT_UNITS[unit]}(?:\s+of)?\s+{_NAMED_AS}"
        rf"(?P<formula>{CHEMICAL_FORMULA}){FORMULA_END}",
        text,
        re.IGNORECASE,
    )
    return [
        match
        for match in found
        if match.group("name") is None
        or names_substance(match.group("name"), match.group("formula"))
    ]


def amounts_stated(text: str, unit: str) -> list[tuple[str, float]]:
    """Each amount ``text`` states in ``unit``, in order, a formula stated twice twice."""
    return [
        (match.group("formula"), float(match.group("amount")))
        for match in amount_matches(text, unit)
    ]


def stated_amounts(text: str, unit: str) -> dict[str, float]:
    """Each amount ``text`` states in ``unit``, by formula; a formula stated twice keeps its
    last (``amounts_stated`` lists both)."""
    return dict(amounts_stated(text, unit))


# What is left of a reactant is its amount minus what reacts: not a mole ratio's answer.
# The one list of these words: the leftover reader and the chemistry gate read it.
LEFT_OVER = re.compile(r"\b(?:remain\w*|left(?:\s*over)?|leftover|excess|unreacted)\b", re.I)
_SENTENCE_END = re.compile(r"(?<=[.?!])\s+")


def sentences(text: str) -> list[str]:
    """``text`` split at ".", "?" or "!" before a space: never at a decimal point ("9.0 g")."""
    return _SENTENCE_END.split(text)


def names_formula(text: str, formula: str) -> bool:
    """``formula`` written in ``text`` as a word of its own: "N2", not the N2 in "N2O"."""
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(formula)}(?![A-Za-z0-9])", text) is not None


def leftover_of_reactant(text: str) -> bool:
    """A leftover word ("left over", "remains", "excess") said of a reactant: in a sentence
    naming a reactant of a written reaction of two or more, one of them weighed or counted in
    moles. "how many edges remain" beside "A -> B", or a nuclide that remains after its
    half-lives ("U -> Th + He"), is no reactant's leftover."""
    equation = _equation(text)
    if equation is None or not LEFT_OVER.search(text):
        return False
    balanced = balance_equation(equation)
    reactants = set(balanced.reactants)
    if not balanced.balanced or len(reactants) < 2:
        return False
    stated = {name for unit in _AMOUNT_UNITS for name, _ in amounts_stated(text, unit)}
    if not stated & reactants:
        return False
    outside = EQUATION_RE.sub(" ", text)
    return any(
        LEFT_OVER.search(sentence) and any(names_formula(sentence, name) for name in reactants)
        for sentence in sentences(outside)
    )


# What the leftover of a reactant would do next: "the remaining O2 would react with 1.0 g more
# H2" asks about the O2, never a product. "What is the mass of the remaining O2?" beside a
# product asked leaves the product's question to the yield (review of #2953).
_LEFT_NAMED = re.compile(
    rf"\b(?:remaining|leftover|unreacted|excess)\s+({CHEMICAL_FORMULA}){FORMULA_END}"
    r"\s+(?:would|will|could|can|might)\s+(?:still\s+)?react",
    re.IGNORECASE,
)


def _target(text: str, equation: str) -> str | None:
    """The species the question asks about, or None when it asks about anything else.

    A product it asks for ("grams of CO2 produced"), or a reactant ("moles of O2 needed",
    "grams of KClO3 needed to produce 3.2 g of O2"). A reactant's leftover or excess is the
    amount minus what reacts, another question, and a species the equation lacks declines.
    """
    balanced = balance_equation(equation)
    if not balanced.balanced:
        return None
    if any(match.group(1) in balanced.reactants for match in _LEFT_NAMED.finditer(text)):
        # "How many grams of the remaining O2 would react…": the reactant is asked about.
        return None
    # The asked substance named in words is the formula it names: "how many moles of oxygen
    # gas" asks O2. Read as no species, the sole product (H2O) was answered (QA, 2026-12-17).
    mentions = substance_mentions(text)
    asked = asked_quantity(text if mentions is None else with_formulas(text, mentions))
    if asked is not None and asked.other:
        # "How many moles of oxygen atoms are needed": no species, so no sole product either
        # (n(H2O) = 0.600 mol was a checked answer; review of #3106).
        return None
    if asked is not None and asked.species is not None:
        product = as_written(asked.species, balanced.products)
        if product is not None:
            return product
        reactant = as_written(asked.species, balanced.reactants)
        if reactant is not None and not LEFT_OVER.search(text):
            return reactant
        return None
    outside = EQUATION_RE.sub(" ", text)
    mentioned = [
        product
        for product in balanced.products
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(product)}(?![A-Za-z0-9])", outside)
    ]
    if len(mentioned) == 1:
        return mentioned[0]
    if len(balanced.products) == 1 and not _NEEDED.search(outside):
        # "How many moles are needed to react with 0.600 mol H2?" asks a reactant it does
        # not name: never the sole product.
        return next(iter(balanced.products))
    return None


# An amount needed or required is a reactant's.
_NEEDED = re.compile(r"\b(?:needed|required|necessary)\b", re.IGNORECASE)
_PRESSURE_UNIT = r"(?:kPa|Pa|mmHg|torr|atm|bar)"
# A bare "C" is no unit here (carbon, the coulomb); one that reads as a temperature was already
# written °C (``services/text/bare_celsius``).
_TEMPERATURE_UNIT = r"(?:°\s*C|deg\s*C|celsius|(?-i:K))"
_CANONICAL_PRESSURE = {
    "kpa": "kPa",
    "pa": "Pa",
    "mmhg": "mmHg",
    "torr": "torr",
    "atm": "atm",
    "bar": "bar",
}


def _celsius(unit: str) -> bool:
    return unit.lower().replace(" ", "") in {"°c", "degc", "celsius"}


def _partial_pressures(text: str) -> tuple[dict[str, float], str] | None:
    """``P(N2) = 600 mmHg`` values with one shared unit (else all converted to atm)."""
    rows = [
        (match.group(1), float(match.group(2)), match.group(3))
        for match in re.finditer(
            rf"P\(({CHEMICAL_FORMULA})\)\s*=\s*({_N})\s*({_PRESSURE_UNIT})(?![A-Za-z])",
            text,
            re.IGNORECASE,
        )
    ]
    labelled = len(re.findall(rf"P\(({CHEMICAL_FORMULA})\)\s*=\s*{_N}", text))
    if not rows or len(rows) != labelled:
        return None
    units = {_CANONICAL_PRESSURE[unit.lower()] for _species, _value, unit in rows}
    if len(units) == 1:
        return {species: value for species, value, _unit in rows}, units.pop()
    return {species: to_atm(value, unit) for species, value, unit in rows}, "atm"


def _pressure_species(text: str, equation: str) -> dict[str, float]:
    """Partial pressures of the equation's gases in atm; empty when a unit is missing."""
    partials = _partial_pressures(text)
    if partials is None:
        return {}
    raw = {species: to_atm(value, partials[1]) for species, value in partials[0].items()}
    balanced = balance_equation(equation)
    if not balanced.balanced:
        return raw
    mapped: dict[str, float] = {}
    for species in (*balanced.reactants, *balanced.products):
        if not counts_in_mass_action(species):
            continue
        if species in raw:
            mapped[species] = raw[species]
            continue
        bare = species[: species.rfind("(")] if "(" in species else species
        if bare in raw:
            mapped[species] = raw[bare]
    return mapped


_NUCLIDE = r"(?:[A-Z][a-z]?-\d+|\d+[A-Z][a-z]?)"


def _labeled(text: str, labels: tuple[tuple[str, str], ...]) -> dict[str, float]:
    found: dict[str, float] = {}
    for key, pattern in labels:
        value = _search(pattern, text)
        if value is not None:
            found[key] = value
    return found
