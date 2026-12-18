# ruff: noqa: RUF002, RUF003 -- replies write ×.
"""A step that turns a value into another quantity: never a slip, so never corrected.

A correction is shown only when the server's own arithmetic of the same quantity, in the same
unit, gives the corrected value. Two steps broke that and wrote false "Corrected:" notes
(physics round, 2026-12-17):

- a unit conversion: "Q = 1.00531 × 10⁻² × 1000" turns m³/s into L/s; read as Q again, its
  10.05 was a slip of 0.01005, and the right 10.05 L/s card was "corrected" to 0.0101 L/s;
- a count or a duration the question states: a heater's 10 kWh a day carded as the 300 kWh of
  30 days was "corrected" to 10 kWh.

So a step is another quantity only when its arithmetic is a product that carries the value
before it whole and adds factors to it, each of them a count or a duration the question states
("30 days", "4 people"), or a unit's factor (``step_units.unit_factor``: a power of ten, 60,
3600, 3.6, …) where the working writes the name in another unit. A factor the chain already
used (the mass of "W = 98 × 3 × 10" after "W = 10 × 9.8 × 3"), g, a mass, a sum ("10 + 90")
or a digit of an exponent never is: those steps stay slips (review of #3119). The carried value
is compared within the rounding of the numbers the step writes ("1.01 × 10⁻² × 1000" carries
0.0100531). A card that states its chain's value times or over a count or a duration the
question states answers another quantity too (``chain_cards``, ``held_cards``).
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Collection, Iterator

from app.modules.chat.worked.question_values import key_of
from app.modules.chat.worked.step_units import unit_factor
from app.modules.chat.worked.tex_arithmetic import evaluate, is_unit_word, plain_arithmetic

# A count or a duration a question states: a number, at most one word, then a time's unit or a
# plural noun that names things ("30 days", "4 people", "6 identical boxes", "2 h").
_COUNTED = re.compile(
    r"(?<![\w.])(\d+(?:\.\d+)?)\s+(?:[a-z]+\s+)?"
    r"(?:(?:second|minute|hour|day|week|month|year|night|shift|session|lesson)s?|h|hrs?|min"
    r"|people|persons|children|men|women|students|pupils|workers|friends|members|guests"
    r"|(?:[a-z]{2,}(?<!s)s))\b",
    re.IGNORECASE,
)
# Plural words that are units or kinds of quantity, never a count of things.
_NOT_COUNTED = frozenset(
    {"metres", "meters", "grams", "kilograms", "newtons", "joules", "watts", "volts", "amps",
     "ohms", "pascals", "litres", "liters", "degrees", "radians", "units", "kilometres",
     "kilometers", "centimetres", "centimeters", "kelvins", "moles", "decibels", "times"}
)  # fmt: skip
# The most factors a step is split into: a school step writes a handful.
_MOST_FACTORS = 8
# How near two values are when the step writes no rounded number: float residue and a
# rounding of the last place a number in the working may carry.
_EDGE = 1e-3


def counted_numbers(question: str) -> frozenset[str]:
    """The counts and durations ``question`` states, as keys (``key_of``)."""
    found = set()
    for match in _COUNTED.finditer(question):
        words = match.group(0).split()[1:]
        # "4 kg boxes" are boxes of 4 kg: a unit between the number and the noun counts nothing.
        if words[-1].lower() not in _NOT_COUNTED and not any(is_unit_word(w) for w in words[:-1]):
            found.add(key_of(match.group(1)))
    return frozenset(found)


def _outer(plain: str) -> str:
    """``plain`` without brackets around the whole of it."""
    while plain.startswith("(") and plain.endswith(")"):
        depth = 0
        for index, char in enumerate(plain):
            depth += {"(": 1, ")": -1}.get(char, 0)
            if depth == 0 and index < len(plain) - 1:
                return plain
        plain = plain[1:-1]
    return plain


def _factors(plain: str, power: int = 1) -> Iterator[tuple[str, int]]:
    """The factors of a product, each with 1 when it multiplies and -1 when it divides; a
    bracket that is itself a product is opened. Raises ValueError on a sum at the top."""
    plain = _outer(plain.strip().lstrip("-"))
    depth, start, sign = 0, 0, power
    for index, char in enumerate(plain):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif depth == 0 and char in "+-" and index and plain[index - 1] not in "*/e(":
            raise ValueError(plain)
        elif depth == 0 and char in "*/" and plain[index - 1 : index + 1] != "**":
            if plain[index : index + 2] == "**":
                continue
            yield from _part(plain[start:index], sign)
            start, sign = index + 1, power if char == "*" else -power
    yield from _part(plain[start:], sign)


def _part(text: str, sign: int) -> Iterator[tuple[str, int]]:
    inner = _outer(text.strip())
    if inner != text.strip() and any(op in inner for op in "*/"):
        yield from _factors(inner, sign)
    else:
        yield text.strip(), sign


def _tolerance(factors: list[tuple[str, int]]) -> float:
    """How far the step's own rounded numbers reach: each decimal's half last place."""
    reach = _EDGE
    for written, _sign in factors:
        number = re.fullmatch(r"\(?(\d+)\.(\d+)(?:e-?\d+)?\)?", written)
        if number is not None:
            reach += 0.5 * 10 ** -len(number.group(2)) / float(f"{number[1]}.{number[2]}")
    return min(reach, 0.05)


def added_factors(value: float, before: float, plain: str) -> list[float] | None:
    """The factors the step ``plain`` puts on ``before`` to reach ``value``: the step is a
    product, some of its factors together carry ``before`` (within the rounding of the numbers
    it writes), and the rest are what it adds. None when it is no such step."""
    try:
        split = list(_factors(plain))
    except ValueError:
        return None
    if not 1 < len(split) <= _MOST_FACTORS or before == 0:
        return None
    worth = [evaluate(written) for written, _sign in split]
    if any(each is None or each == 0 for each in worth):
        return None
    tolerance = _tolerance(split)
    signed = [(each or 0.0) ** sign for each, (_written, sign) in zip(worth, split, strict=True)]
    for size in range(1, len(signed)):
        for carried in itertools.combinations(range(len(signed)), size):
            kept = math.prod(signed[index] for index in carried)
            if math.isclose(abs(kept), abs(before), rel_tol=tolerance):
                added = [signed[i] for i in range(len(signed)) if i not in carried]
                if math.isclose(abs(kept * math.prod(added)), abs(value), rel_tol=tolerance):
                    return added
    return None


def converts(
    value: float,
    before: float | None,
    plain: str,
    counts: Collection[str],
    *,
    unit_change: bool,
) -> bool:
    """The step ``plain`` (plain arithmetic) works ``before`` into ``value`` by factors it adds,
    each a count or a duration the question states (``counts``) or, where the working writes
    the name in another unit (``unit_change``), a unit's factor ("2e-3 * 1000 * 60" for m³/s
    in L/min): another quantity under the same name (the module docstring)."""
    if before is None:
        return False
    added = added_factors(value, before, plain)
    return bool(added) and all(
        _counted(factor, counts) or (unit_change and unit_factor(abs(factor)))
        for factor in added or ()
    )


def _counted(factor: float, counts: Collection[str]) -> bool:
    size = abs(factor)
    return key_of(repr(size)) in counts or (size < 1 and key_of(repr(1 / size)) in counts)


def another_quantity(
    before: float, later: str, counts: Collection[str], *, unit_change: bool
) -> bool:
    """The line ``later`` (TeX) works a name's value ``before`` into another quantity ("E = 2 ×
    5", then "E = 2 × 5 × 30" for 30 days): no slip (``working_check``)."""
    plain = plain_arithmetic(later)
    value = evaluate(plain) if plain is not None else None
    return (
        value is not None
        and plain is not None
        and converts(value, before, plain, counts, unit_change=unit_change)
    )


def scaled_by_the_question(value: float, before: float, counts: Collection[str]) -> bool:
    """``value`` is ``before`` times or over a count or a duration the question states (30
    days, 4 people): a total or a share of it, another quantity. Never g, a mass or a power."""
    if before == 0:
        return False
    ratio = abs(value / before)
    for key in counts:
        factor = abs(float(key))
        if factor not in (0.0, 1.0) and any(
            math.isclose(ratio, each, rel_tol=_EDGE) for each in (factor, 1 / factor)
        ):
            return True
    return False


def renamed(reply: str) -> frozenset[str]:
    """The names ``reply``'s working writes in more than one unit ("Q = … m³/s", then "Q = …
    L/s"), as written and as plain names: a unit's factor on one of them is a conversion
    (``converts``)."""
    from app.modules.chat.worked.statement_sides import statement_parts
    from app.modules.chat.worked.tex_arithmetic import math_statement_spans
    from app.modules.chat.worked.working_claims import plain_name
    from app.modules.chat.worked.working_units import unit_after

    units: dict[str, set[str]] = {}
    for segment, _follows, at in math_statement_spans(reply):
        parts, _starts = statement_parts(segment, at)
        names = {parts[0].strip(), plain_name(parts[0])} if len(parts) > 1 else set()
        for part in parts[1:]:
            unit = unit_after(part.strip())
            for name in names - {""} if unit else ():
                units.setdefault(name, set()).add(unit)
    return frozenset(name for name, written in units.items() if len(written) > 1)
