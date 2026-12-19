"""The relations a question's own values must keep, tested on those values.

A question can state values that cannot all hold: "a lever balances a load of 1200 N with
an effort of 80 N, 2 m from the load and 3 m from the effort" (live, 2026-11-18) has
1200 N at 2 m (2400 N·m) on one side and 80 N at 3 m (240 N·m) on the other, and its MA
of 15 over a VR of 1.5 is an efficiency of 1000%. A reply that works each part from the
numbers gives four right sums and never says the question is broken.

The model that writes the setup also writes the relations the question's words or a law
require of its values (``FormalProblem.checks``): a stated balance, an equilibrium, a bound
(an efficiency at most 100%). The server tests each on the givens and its own solution,
here, with no word list: a relation broken by more than ``SLACK``, or by more than the
rounding its givens are written to carries through it (``_slack``), is reported with its
two sides, in the units the setup writes them in.
"""

from __future__ import annotations

import logging
import math
import re
from typing import Any

from app.services.formal.answer import FormalValue, StatedConflict, card_maths_of
from app.services.formal.maths import Setup, in_unit, kind_of, sympy_tree, unit_registry
from app.services.formal.problem import Check

logger = logging.getLogger(__name__)

# Rounding in the question's own numbers (a load "of about 1200 N") is no contradiction.
SLACK = 0.02
_RELATION = re.compile(r"<=|>=|==|=|<|>")
# The relation the two sides stand in when the check is broken.
_BROKEN = {"=": "\\neq", "==": "\\neq", "<=": ">", "<": ">", ">=": "<", ">": "<"}
_MEANING_MARKS = re.compile(r"[*_`#<>\[\]|$\\]")


def broken_checks(
    checks: list[Check],
    setup: Setup,
    solutions: list[dict[Any, Any]],
    answers: list[FormalValue],
) -> list[StatedConflict]:
    """Each check the values break, in the order the setup wrote them."""
    values = _one_solution(setup, solutions, answers)
    if values is None:
        return []
    broken: list[StatedConflict] = []
    for check in checks:
        try:
            conflict = _broken(check, setup, values)
        except Exception as exc:  # a check that does not read is no check
            logger.info("formal check not read (%s)", type(exc).__name__)
            continue
        if conflict is not None:
            broken.append(conflict)
    return broken


def _one_solution(
    setup: Setup, solutions: list[dict[Any, Any]], answers: list[FormalValue]
) -> dict[Any, float] | None:
    """The givens and the solution the answers were taken from: the only one, or the one
    holding the first answer's value. None when no one solution is that."""
    real = []
    for solution in solutions:
        try:
            real.append({s: float(v.evalf()) for s, v in solution.items()})
        except (TypeError, ValueError):
            continue
    if len(real) > 1 and answers:
        first = setup.symbols[answers[0].symbol]
        real = [
            numbers
            for numbers in real
            if first in numbers
            and math.isclose(
                in_unit([numbers[first]], answers[0].unit)[0], answers[0].value, rel_tol=1e-6
            )
        ]
    if len(real) > 1 or (not real and solutions):
        return None
    return setup.values | (real[0] if real else {})


def _broken(check: Check, setup: Setup, values: dict[Any, float]) -> StatedConflict | None:
    from app.services.law_binding.expression import parse

    relations = _RELATION.findall(check.relation)
    if len(relations) != 1:
        return None
    left_text, right_text = (side.strip() for side in _RELATION.split(check.relation))
    known = dict(setup.symbols)
    sides = [sympy_tree(parse(text.replace("^", "**")), known) for text in (left_text, right_text)]
    if len(known) != len(setup.symbols):
        return None  # a symbol the setup never declared
    left, right = (float(side.subs(values).evalf()) for side in sides)
    relation = relations[0]
    if not _breaks(left, right, relation, _slack(sides, setup, values)):
        return None
    return StatedConflict(
        meaning=plain_words(check.meaning),
        relation=_relation_latex(sides, relation),
        left=_side(sides[0], left_text, left, setup),
        broken=_BROKEN[relation],
        right=_side(sides[1], right_text, right, setup),
    )


_HOLDS = {"=": "=", "==": "=", "<=": "\\le", "<": "<", ">=": "\\ge", ">": ">"}


def _relation_latex(sides: list[Any], relation: str) -> str:
    import sympy

    left, right = (sympy.latex(side) for side in sides)
    return f"{left} {_HOLDS[relation]} {right}"


# The most the givens' written rounding may excuse, all of them together: "1 m" is half a
# metre either way by its last place, and four givens' rounding added up (a lever's two
# loads and arms) excused a 17% gap (review of #3133); a school question means its values.
_MOST_PRECISION = 0.05


def _slack(sides: list[Any], setup: Setup, values: dict[Any, float]) -> float:
    """How far a check may be off and still hold: ``SLACK``, or what the givens' written
    rounding carries through each side, whichever is more. Each given counts its precision
    times how strongly the side moves with it (its power: a speed squared counts twice), and
    the whole is at most ``_MOST_PRECISION``. "Dropped from 12 m, it lands at 15 m/s" is
    15.3 m/s written to two figures, never a contradiction (review)."""
    carried = sum(_carried(side, setup, values) for side in sides)
    return max(SLACK, min(carried, _MOST_PRECISION))


def _carried(side: Any, setup: Setup, values: dict[Any, float]) -> float:
    """The relative rounding ``side`` carries from the givens in it: each one's precision
    times the side's sensitivity to it, |x/f · ∂f/∂x|, at the setup's values."""
    import sympy

    total = 0.0
    at = float(side.subs(values).evalf())
    for symbol in side.free_symbols:
        precision = min(setup.precision.get(symbol, 0.0), _MOST_PRECISION)
        if not precision or not at:
            continue
        try:
            slope = float(sympy.diff(side, symbol).subs(values).evalf())
        except (TypeError, ValueError):
            continue
        total += precision * abs(values[symbol] * slope / at)
    return total


def _breaks(left: float, right: float, relation: str, slack: float = SLACK) -> bool:
    size = max(abs(left), abs(right))
    if size == 0:
        return False
    gap = (left - right) / size
    if relation in {"=", "=="}:
        return abs(gap) > slack
    if relation in {"<=", "<"}:
        return gap > slack
    return -gap > slack


def _side(expression: Any, text: str, value: float, setup: Setup) -> str:
    """A side's value as card maths, in the units its symbols are written in: a moment of
    1200 N at 2 m is 2400 N·m, not 2400 kg·m²/s²."""

    try:
        kind = kind_of(expression, setup.written_units)
        # The written units' own factor to base (cm to m), not the side's coefficients:
        # "2*MA" of an MA of 15 is 30, and "MA/VR*100" a percent, not divided away (review).
        scale = float(kind.to_base_units().magnitude) / float(kind.magnitude)
        shown = value / scale if scale else value
        unit = "" if kind.dimensionless else _in_order(kind.units, text, setup)
    except Exception as exc:  # pint: no unit for it; the number alone
        logger.info("formal check side in base units (%s)", type(exc).__name__)
        shown, unit = value, ""
    return card_maths_of(shown, unit)


def _in_order(units: Any, text: str, setup: Setup) -> str:
    """``units`` with its factors in the order the side names their symbols: a moment
    ``L*d`` is N·m, where pint's own order (by name) wrote m·N."""

    first: dict[str, int] = {}
    for at, name in enumerate(re.findall(r"[A-Za-z_]\w*", text)):
        symbol = setup.symbols.get(name)
        unit = setup.written_units.get(symbol) if symbol is not None else None
        for unit_name in getattr(unit, "_units", {}):
            first.setdefault(unit_name, at)
    items = sorted(units._units.items(), key=lambda item: first.get(item[0], len(first)))
    up = [_power(unit_registry().get_symbol(name), power) for name, power in items if power > 0]
    down = [_power(unit_registry().get_symbol(name), -power) for name, power in items if power < 0]
    if not down:
        return "*".join(up)
    under = down[0] if len(down) == 1 else f"({'*'.join(down)})"
    return f"{'*'.join(up) or '1'}/{under}"


def _power(symbol: str, power: float) -> str:
    return symbol if power == 1 else f"{symbol}**{power:g}"


def plain_words(words: str) -> str:
    """The model's few words, as plain text: no markup, no maths, no trailing stop."""
    return " ".join(_MEANING_MARKS.sub("", words).split()).rstrip(" .;:")
