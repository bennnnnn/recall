"""Why a solved reading may share a reply's misreading, so agreeing with it checks nothing.

Two models of different companies reading a question alike check a card (owner, 2026-12-18;
``chat.formal_turn``), but a misreading both make uses the right numbers in the wrong
equation, and the server solves that just as well. What the setup itself shows of it:

- **a number left out:** each number the question writes, place by place, that no answer is
  worked from (``left_out.numbers_left_out``). A number written twice is two values: "rides
  10 km at 20 km/h and returns at 10 km/h" read as (20 + 10)/2 uses one 10 and leaves the
  10 km out (review of #3129, a round trip's average speed checked at the mean);
- **a percentage in an equation:** a percentage given written into a bare equation, not the
  server's named relation: two models read "$80 after a 20% discount" as 80 * 1.2 alike;
- **an average of rates by count:** an answer of a quotient kind (a speed, a price per kilo,
  a density) that is the plain mean of the givens of its own kind it is worked from. Such a
  mean weighs each by one, where a rate's average weighs each by what it is per (the time
  of each leg): "goes to town at 20 km/h and returns at 10 km/h" averages 13.3 km/h, not 15
  (review of #3129). Right only when those weights are equal, which the question would have
  to say; it then costs only the check. A mean of plain amounts (scores, lengths) is no rate.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from typing import Any

from app.services.formal.answer import FormalValue
from app.services.formal.left_out import numbers_left_out
from app.services.formal.maths import Setup, as_quantity
from app.services.formal.problem import FormalProblem

logger = logging.getLogger(__name__)


def reading_doubts(
    setup: Setup,
    problem: FormalProblem,
    answers: Sequence[FormalValue],
    worked_from: Sequence[set[Any]],
    question: str,
) -> list[str]:
    """The doubts of the module docstring; ``worked_from``: each answer's givens, in order."""
    givens = set().union(*worked_from) - setup.constants
    used = [setup.written[symbol] for symbol in givens]
    # A standard constant the question states (g = 10) is used.
    used += [setup.written[constant] for constant in setup.constants if constant in setup.written]
    doubts = [f"left out {number}" for number in numbers_left_out(question, used)]
    if not problem.relations:
        in_equations = {s for left, right in setup.equations for s in (left - right).free_symbols}
        percents = [
            symbol
            for symbol in setup.values
            if symbol in in_equations and str(setup.written_units.get(symbol, "")) == "percent"
        ]
        if percents:
            doubts.append("a percentage in an equation")
    if any(
        _mean_of_rates(setup, answer, symbols - setup.constants)
        for answer, symbols in zip(answers, worked_from, strict=True)
    ):
        doubts.append("an average of rates by count")
    return doubts


def _mean_of_rates(setup: Setup, answer: FormalValue, givens: set[Any]) -> bool:
    """``answer`` is of a quotient kind and the plain mean of two or more of ``givens`` of
    its kind (each in base SI)."""
    try:
        value = as_quantity(answer.value, answer.unit).to_base_units()
    except Exception as exc:  # pint: a unit it cannot read is no rate to doubt
        logger.info("formal setup: an answer's unit not read (%s)", type(exc).__name__)
        return False
    kind = value.dimensionality
    if not any(power < 0 for power in dict(kind).values()):
        return False
    peers = [setup.values[s] for s in givens if setup.units[s].dimensionality == kind]
    if len(peers) < 2:
        return False
    mean = sum(peers) / len(peers)
    return math.isclose(float(value.magnitude), mean, rel_tol=1e-6, abs_tol=1e-12)
