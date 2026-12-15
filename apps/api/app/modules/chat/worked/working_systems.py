"""Values a reply solves equations for, put back into those equations.

A slip in solving simultaneous equations is no slip in any one line: "8I₁ + 6I₂ = 10" and
"6I₁ + 10I₂ = 6" were right, and "I₁ = 15/13 A, I₂ = 1/13 A" followed, which satisfies
neither (they are 1.45 A and -0.27 A; live, 2026-11-21, two batteries in parallel). Here the
equations a reply writes in two or more unknowns are kept, and when every one of their unknowns
is later given a value of plain numbers, each equation must still hold.

Only equations of numbers and single-letter unknowns (``I_1``, ``x``, ``T_{2}``) are read; a
formula with a function, a unit or a word is left alone, and so is an unknown given two
different values (a name reused for another part).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

import numpy as np

from app.modules.chat.worked.tex_arithmetic import (
    evaluate,
    is_unit_word,
    math_statements,
    plain_arithmetic,
)
from app.modules.chat.worked.working_numbers import half_last_place

# An unknown: one letter, with a subscript ("I_1", "T_{2}", "x").
_UNKNOWN = re.compile(r"(?<![\\A-Za-z])([A-Za-z])(?:_\{?([A-Za-z0-9]{1,3})\}?)?(?![A-Za-z{])")
_TOLERANCE = 0.005
# A value's unit: \\mathrm or \\text, or a bare symbol after a space ("15/13 A"); "2k" is a
# product, never 2 in kelvins (review, #2520). It opens where its run of blanks and TeX spaces
# does: a search from each of them read the whole run again (quadratic, the regex scan of
# 2026-12-14), and the run's first finds every match a later one would.
_TRAILING_UNIT = re.compile(
    r"(?<!\s)(?<!\\[,;! ])(?!(?<=\\) )"
    r"(?:(?:\s|\\[,;! ])*\\(?:mathrm|text)\s*\{[^{}]*\}|(?:\s|\\[,;! ])+(?P<bare>[A-Za-zΩ]{1,3}))\s*$"
)
_UNIT_MARK = re.compile(r"\\[,;! ]|\\(?:mathrm|text|operatorname)\b|[Ω°]")


@dataclass(frozen=True)
class UnheldEquation:
    """An equation the reply wrote, and the values it gave that do not satisfy it."""

    equation: str
    values: dict[str, float]


def unheld_equations(reply: str) -> list[UnheldEquation]:
    """Each equation in two or more unknowns that the values the reply gives them break.

    Only equations that determine their unknowns are a system: one relation written in two
    forms is not. "Convert 150° to radians and 5π/4 radians to degrees" wrote r = d * π/180
    in (a) (twice) and d = r * 180/π in (b), one relation of r and d, and the reply ended
    "Check these values: r = 2.62, d = 225.00 do not satisfy …" (maths QA round,
    2026-12-02)."""

    equations: list[tuple[str, str, str, list[str], int]] = []
    values: dict[str, set[float]] = {}
    # Each value's unit as written: 6770000 m and 400 km are no terms of one sum.
    units: dict[str, set[str]] = {}
    # Each value's decimal places as written: 0.76 may be 22/29 to two (review, #2520).
    places: dict[str, int] = {}
    # Where each value is first given: a system's values are its solution, written after it.
    first_given: dict[str, int] = {}
    for at, segment in enumerate(math_statements(reply)):
        if segment.count("=") != 1 or "\\approx" in segment:
            continue
        left, right = (side.strip() for side in segment.split("="))
        unknown_left = _UNKNOWN.fullmatch(left)
        # A value may end in its unit ("I_1 = \\frac{15}{13} A", "7.2\\,\\mathrm{V}").
        bare = _without_unit(right)
        value = evaluate(plain) if (plain := plain_arithmetic(bare)) is not None else None
        if unknown_left is not None and value is not None:
            key = unknown_left.group(1) + (
                f"_{unknown_left.group(2)}" if unknown_left.group(2) else ""
            )
            values.setdefault(key, set()).add(round(value, 9))
            units.setdefault(key, set()).add(_unit_of(right, bare))
            places[key] = max(places.get(key, 0), _places(bare))
            first_given.setdefault(key, at)
            continue
        # An equation with a unit or a word in it is a formula, not a system to hold.
        if _UNIT_MARK.search(segment):
            continue
        found = _template(left, right)
        # The same equation written again ("Solve for r", then the formula) is one equation.
        if found is not None and not any(_same(segment, kept[0]) for kept in equations):
            equations.append((segment, *found, at))
    # A system is two or more equations in the same unknowns, written before the values that
    # solve it: a point given beside a line ("2x + 3y = 7", x = 1, y = 4) solves nothing.
    equations = [
        found
        for found in equations
        if all(found[4] < first_given.get(name, -1) for name in found[3])
    ]
    systems = Counter(frozenset(found[3]) for found in equations)
    determined = {
        names
        for names in systems
        if _determines(
            [(found[1], found[2]) for found in equations if frozenset(found[3]) == names], names
        )
    }
    out: list[UnheldEquation] = []
    for segment, left, right, unknowns, _at in equations:
        if len(set(unknowns)) < 2 or systems[frozenset(unknowns)] < 2:
            continue
        if frozenset(unknowns) not in determined:
            continue
        if any(len(values.get(name, ())) != 1 for name in unknowns):
            continue
        if len({unit for name in unknowns for unit in units.get(name, set())}) > 1:
            continue
        given = {name: next(iter(values[name])) for name in unknowns}
        if not _holds(left, right, given, places):
            out.append(UnheldEquation(segment, given))
    return out


# A point no school system is built around, where each equation's slope is read.
_PROBE = 1.37
_STEP = 1e-6
_NEWTON_STEPS = 30


def _on_first(left: str, right: str, point: dict[str, float], name: str) -> dict[str, float] | None:
    """``point`` moved along ``name`` onto the first equation (Newton's method), or None."""
    value = point[name]
    for _ in range(_NEWTON_STEPS):
        off = _difference(left, right, {**point, name: value})
        moved = _difference(left, right, {**point, name: value + _STEP})
        if off is None or moved is None or moved == off:
            return None
        if abs(off) < 1e-10:
            return {**point, name: value}
        value -= off * _STEP / (moved - off)
    return None


def _determines(sides: list[tuple[str, str]], names: frozenset[str]) -> bool:
    """The equations ``left = right`` fix their unknowns: on the first equation's solutions,
    their slopes are as many independent rows as there are unknowns. ``r = d * π/180`` and
    ``\\frac{r}{d} = \\frac{\\pi}{180}`` are one relation (rank 1 for two unknowns);
    8I₁ + 6I₂ = 10 and 6I₁ + 10I₂ = 6 are two. What cannot be read counts as a system,
    as before."""
    order = sorted(names)
    probe = {name: _PROBE + 0.61 * at for at, name in enumerate(order)}
    point = _on_first(*sides[0], probe, order[-1])
    if point is None:
        return True
    rows: list[list[float]] = []
    for left, right in sides:
        base = _difference(left, right, point)
        if base is None:
            return True
        row = []
        for name in order:
            moved = _difference(left, right, {**point, name: point[name] + _STEP})
            if moved is None:
                return True
            row.append((moved - base) / _STEP)
        rows.append(row)
    scale = max((abs(value) for row in rows for value in row), default=0.0) or 1.0
    return int(np.linalg.matrix_rank(np.array(rows) / scale, tol=1e-4)) >= len(order)


def _same(one: str, other: str) -> bool:
    """One equation written twice, its spacing aside."""
    return re.sub(r"\s+", "", one) == re.sub(r"\s+", "", other)


def _holds(left: str, right: str, given: dict[str, float], places: dict[str, int]) -> bool:
    """``left = right`` with ``given`` put in, within what the values' own rounding moves it:
    each value up to half its last place, times how much the equation moves with it."""
    off = _difference(left, right, given)
    if off is None:
        return True
    slack = 0.0
    for name, value in given.items():
        if places.get(name, 0) <= 0:
            continue
        moved = _difference(left, right, {**given, name: value + half_last_place(places[name])})
        if moved is None:
            return True
        slack += abs(moved - off)
    held_left = evaluate(_put(left, given)) or 0.0
    held_right = evaluate(_put(right, given)) or 0.0
    scale = max(abs(held_left), abs(held_right), 1.0)
    return abs(off) <= slack * (1 + 1e-9) + _TOLERANCE * scale


def _difference(left: str, right: str, given: dict[str, float]) -> float | None:
    """``left - right`` with ``given`` put in, or None when a side cannot be worked out."""
    held_left, held_right = evaluate(_put(left, given)), evaluate(_put(right, given))
    return None if held_left is None or held_right is None else held_left - held_right


_DECIMALS = re.compile(r"\d\.(\d+)")


def _places(value: str) -> int:
    """The most decimal places a written value shows: 0 for an exact one (15/13, 3)."""
    return max((len(found) for found in _DECIMALS.findall(value)), default=0)


def _without_unit(right: str) -> str:
    """``right`` without the unit it ends in. A bare letter is a unit only when it is one's
    symbol ("15/13 A"): in "x = 7 - 2 y" the y is an unknown, and x is no 5 (review, #2520)."""
    found = _TRAILING_UNIT.search(right)
    if found is None or (found["bare"] is not None and not is_unit_word(found["bare"])):
        return right
    return right[: found.start()]


_UNIT_WORD = re.compile(r"\\(?:mathrm|text)\s*\{([^{}]*)\}")


def _unit_of(right: str, bare: str) -> str:
    """The unit a value is written in: its \\mathrm/\\text words and a bare unit after it."""
    words = _UNIT_WORD.findall(right)
    tail = right[len(bare) :].strip()
    if tail and not tail.startswith("\\"):
        words.append(tail)
    return " ".join(sorted("".join(word.split()) for word in words))


def _template(left: str, right: str) -> tuple[str, str, list[str]] | None:
    """Both sides with each unknown as ``{name}``, when they are numbers and unknowns only."""

    unknowns: list[str] = []
    sides: list[str] = []
    for side in (left, right):
        parts: list[str] = []
        at = 0
        for match in _UNKNOWN.finditer(side):
            key = match.group(1) + (f"_{match.group(2)}" if match.group(2) else "")
            unknowns.append(key)
            parts += [side[at : match.start()], " (1) "]
            at = match.end()
        parts.append(side[at:])
        probe = plain_arithmetic("".join(parts))
        if probe is None:
            return None
        sides.append(side)
    return (sides[0], sides[1], unknowns) if unknowns else None


def _put(side: str, given: dict[str, float]) -> str:
    """``side`` as plain arithmetic, each unknown replaced by its value."""

    def value(match: re.Match[str]) -> str:
        key = match.group(1) + (f"_{match.group(2)}" if match.group(2) else "")
        return f" ({given[key]!r}) "

    return plain_arithmetic(_UNKNOWN.sub(value, side)) or ""
