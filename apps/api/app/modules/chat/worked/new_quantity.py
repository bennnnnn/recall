# ruff: noqa: RUF002, RUF003 -- replies write ×.
"""A step that turns a value into another quantity: never a slip, so never corrected.

A correction is shown only when the server's own arithmetic of the same quantity, in the same
unit, gives the corrected value. Two steps broke that and wrote false "Corrected:" notes
(physics round, 2026-12-17):

- a unit conversion: "Q = 1.00531 × 10⁻² × 1000" turns m³/s into L/s; read as Q again, its
  10.05 was a slip of 0.01005, and the right 10.05 L/s card was "corrected" to 0.0101 L/s;
- a count or a duration the question states: a heater's 10 kWh a day carded as the 300 kWh of
  30 days was "corrected" to 10 kWh.

So a step that multiplies or divides a value by a unit's factor (``step_units.unit_factor``:
a power of ten, 60, 3600, 3.6, …) or by a number the question states, written in the step itself, starts another
quantity (``working_chain``, ``working_check``), and a card that states its chain's value
times or over a number the question states answers another quantity (``chain_cards``).
"""

from __future__ import annotations

import math
import re
from collections.abc import Collection

from app.modules.chat.worked.question_values import key_of
from app.modules.chat.worked.step_units import unit_factor
from app.modules.chat.worked.tex_arithmetic import evaluate, plain_arithmetic

_NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?(?:e[-+]?\d+)?)(?![\w.])")


def _times(value: float, before: float, factor: float) -> bool:
    """``value`` is ``before`` times or over ``factor``, sign apart."""
    if before == 0 or factor in (0.0, 1.0):
        return False
    ratio = abs(value / before)
    return math.isclose(ratio, factor, rel_tol=1e-3) or math.isclose(
        ratio, 1 / factor, rel_tol=1e-3
    )


def converts(value: float, before: float | None, plain: str, question: Collection[str]) -> bool:
    """The step ``plain`` (plain arithmetic) works ``before`` into ``value`` by the factors it
    writes, each a unit's or a number the question states (``question``, ``key_of`` keys):
    one of them, or all of them together ("2e-3 * 1000 * 60" for m³/s in L/min)."""
    if before is None:
        return False
    factors = [
        float(written)
        for written in _NUMBER.findall(plain)
        if key_of(written) in question or unit_factor(float(written))
    ]
    together = math.prod(factors) if len(factors) > 1 else None
    return any(_times(value, before, factor) for factor in [*factors, together] if factor)


def another_quantity(before: float, later: str, question: Collection[str]) -> bool:
    """The line ``later`` (TeX) works a name's value ``before`` by a unit's factor or a number
    the question states ("E = 2 × 5", then "E = 2 × 5 × 30" for 30 days): another quantity
    under the same name, no slip (``working_check``)."""
    plain = plain_arithmetic(later)
    value = evaluate(plain) if plain is not None else None
    return value is not None and plain is not None and converts(value, before, plain, question)


def scaled_by_the_question(value: float, before: float, question: Collection[str]) -> bool:
    """``value`` is ``before`` times or over a number the question states (30 days, 4 people):
    a total or a share of it, another quantity."""
    for key in question:
        try:
            factor = abs(float(key))
        except ValueError:
            continue
        if _times(value, before, factor):
            return True
    return False
