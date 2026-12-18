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
before it whole and adds factors to it, each one of:

- a count or a duration the question states ("30 days", "4 people"), never a mass, a power or
  any other unit's amount ("2 tonnes"), and never one the name's own working already used,
  or its reciprocal ("a = 20/4", then "a = 5 × 4" is a slip);
- a unit's factor, only where this step changes the unit the name is written in (the unit
  before the step against the unit at or after it), and only the right way round: m/s to km/h
  is × 3.6, never ÷ 3.6 (``working_units.converted``; a unit Pint cannot read leaves the
  loose test, ``step_units.unit_factor``).

A sum ("10 + 90") or a digit of an exponent never is. The carried value is compared within the
rounding of the numbers the step writes ("1.01 × 10⁻² × 1000" carries 0.0100531). A card that
states its chain's value times or over a count or a duration the question states answers
another quantity too (``chain_cards``, ``working_cards``), unless the card is a number the
question gives (a car's "20 m/s in 4 seconds" carded 20 for its 5 m/s²) or the count is one
the working already used. Each review example of #3119 is a test (``test_new_quantity``).
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from functools import cached_property

from app.modules.chat.worked.question_values import key_of, question_numbers
from app.modules.chat.worked.step_units import unit_factor
from app.modules.chat.worked.tex_arithmetic import evaluate, is_unit_word, plain_arithmetic

# A count or a duration a question states: a number, at most one word, then a time's unit or a
# plural noun that names things ("30 days", "4 people", "6 identical boxes", "2 h").
_TIMES = (
    r"(?:second|minute|hour|day|week|month|year|night|shift|session|lesson)s?|h|hrs?|min"
    r"|people|persons|children|men|women|students|pupils|workers|friends|members|guests"
)
_COUNTED = re.compile(
    rf"(?<![\w.,])(\d+(?:\.\d+)?)\s+(?:[a-z]+\s+)?((?:{_TIMES})\b|[a-z]{{2,}}(?<!s)s\b)",
    re.IGNORECASE,
)
_TIME_WORD = re.compile(rf"(?:{_TIMES})", re.IGNORECASE)
# Plural words that are kinds of quantity, never a count of things.
_NOT_COUNTED = frozenset({"units", "times", "kilos", "lbs", "degrees", "radians"})
# The most factors a step is split into: a school step writes a handful.
_MOST_FACTORS = 8
# How near two values are when the step writes no rounded number: float residue and a
# rounding of the last place a number in the working may carry.
_EDGE = 1e-3
# A number written in a step or a working, standalone: never a digit of a name ("Q3", "m^2").
_WRITTEN = re.compile(r"(?<![\w.^_])(?<![\^_]\{)\d+(?:\.\d+)?(?![\w.])")


def _a_unit(word: str) -> bool:
    """``word``, or its singular, is a unit Pint reads ("tonnes", "pounds", "kilowatts")."""
    from app.modules.chat.worked.working_units import quantity_unit

    lowered = word.lower()
    return any(
        quantity_unit(each) is not None or is_unit_word(each)
        for each in {lowered, lowered[:-1], lowered.removesuffix("es")}
    )


def counted_numbers(question: str) -> frozenset[str]:
    """The counts and durations ``question`` states, as keys (``key_of``)."""
    found = set()
    for match in _COUNTED.finditer(question):
        words = match.group(0).split()[1:]
        noun = match.group(2)
        if any(is_unit_word(word) for word in words[:-1]):
            continue  # "4 kg boxes" are boxes of 4 kg
        if _TIME_WORD.fullmatch(noun) or (noun.lower() not in _NOT_COUNTED and not _a_unit(noun)):
            found.add(key_of(match.group(1)))
    return frozenset(found)


def numbers_in(text: str) -> frozenset[str]:
    """The standalone numbers ``text`` (TeX or plain) writes, as keys."""
    return frozenset(key_of(found.group()) for found in _WRITTEN.finditer(text))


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


def _counted(factor: float, counts: Collection[str], used: Collection[str]) -> bool:
    """``factor`` (or its reciprocal) is a count the question states the working never used."""
    size = abs(factor)
    keys = {key_of(repr(size)), key_of(repr(1 / size))} if size else set()
    return bool(keys & set(counts)) and not keys & set(used)


def _right_way(factors: list[float], units: tuple[str, str]) -> bool:
    """``factors`` together turn a value in ``units[0]`` into one in ``units[1]``."""
    from app.modules.chat.worked.working_units import converted, quantity_unit

    start, end = (quantity_unit(unit) for unit in units)
    factor = converted(1.0, start, end) if start is not None and end is not None else None
    if factor is None:
        # A unit Pint cannot read, or one read only in part ("\\text{m}^3/\\text{s}" as s):
        # the loose test.
        return all(unit_factor(abs(each)) for each in factors)
    return math.isclose(abs(math.prod(factors)), factor, rel_tol=_EDGE * 5)


@dataclass(frozen=True)
class Steps:
    """What tells a step that makes another quantity from a slip: the question's counts and
    durations, and the units the reply writes each name in, by place."""

    counts: frozenset[str] = frozenset()
    reply: str = ""
    question: frozenset[str] = frozenset()

    @classmethod
    def of(cls, question: str, reply: str) -> Steps:
        return cls(counted_numbers(question), reply, question_numbers(question))

    @cached_property
    def _units(self) -> dict[str, list[tuple[int, str]]]:
        """Each name's units as the reply writes them, with where."""
        from app.modules.chat.worked.statement_sides import plain_name, statement_parts
        from app.modules.chat.worked.tex_arithmetic import math_statement_spans
        from app.modules.chat.worked.working_units import unit_after

        found: dict[str, list[tuple[int, str]]] = {}
        for segment, _follows, at in math_statement_spans(self.reply):
            parts, starts = statement_parts(segment, at)
            if len(parts) < 2 or not (name := plain_name(parts[0])):
                continue
            for part, start in zip(parts[1:], starts[1:], strict=False):
                if unit := unit_after(part.strip()):
                    # Read only in part ("\\text{m}^3/\\text{s}" as s): no way round is sure.
                    first = re.search(r"\\(?:mathrm|text|textrm|rm)\s*\{", part)
                    slash = first is not None and "/" in part[first.start() :]
                    partial = slash and "/" not in unit
                    found.setdefault(name, []).append((start, f"?{unit}" if partial else unit))
        return found

    def unit_change(self, name: str, at: int) -> tuple[str, str] | None:
        """The unit ``name`` is written in before ``at`` and the one at or after it, when the
        working changes it there."""
        from app.modules.chat.worked.statement_sides import plain_name

        written = self._units.get(plain_name(name), [])
        before = [unit for start, unit in written if start < at]
        after = [unit for start, unit in written if start >= at]
        if before and after and before[-1] != after[0]:
            return before[-1], after[0]
        return None

    def converts(
        self, value: float, before: float | None, plain: str, *, name: str, at: int, used: str
    ) -> bool:
        """The step ``plain`` (plain arithmetic) at ``at`` works ``before`` into ``value`` by
        factors it adds (the module docstring); ``used`` is the name's working before it."""
        if before is None:
            return False
        added = added_factors(value, before, plain)
        if not added:
            return False
        kept = numbers_in(used)
        rest = [factor for factor in added if not _counted(factor, self.counts, kept)]
        if not rest:
            return True
        units = self.unit_change(name, at)
        return units is not None and _right_way(rest, units)

    def another(self, before: float, later: str, *, name: str, at: int, used: str) -> bool:
        """The line ``later`` (TeX) works a name's value ``before`` into another quantity
        ("E = 2 × 5", then "E = 2 × 5 × 30" for 30 days): no slip (``working_check``)."""
        plain = plain_arithmetic(later)
        value = evaluate(plain) if plain is not None else None
        return (
            value is not None
            and plain is not None
            and self.converts(value, before, plain, name=name, at=at, used=used)
        )

    def scaled(self, value: float, before: float, used: str) -> bool:
        """A card's ``value`` is ``before`` times or over a count or a duration the question
        states (30 days, 4 people) the working never used: a total or a share of it, another
        quantity. Never a number the question gives ("20 m/s in 4 seconds" carded 20)."""
        if before == 0 or key_of(repr(abs(value))) in self.question:
            return False
        ratio = abs(value / before)
        kept = numbers_in(used)
        return any(
            _counted(float(key), self.counts, kept)
            and any(math.isclose(ratio, each, rel_tol=_EDGE) for each in (f, 1 / f))
            for key in self.counts
            if (f := abs(float(key))) not in (0.0, 1.0)
        )
