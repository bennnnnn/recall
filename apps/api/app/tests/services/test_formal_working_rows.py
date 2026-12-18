"""A rebuilt working shows the values written into its formula, then the arithmetic, then the
result: it never jumps from a formula to its answer (live chat, 2026-12-17: a 15% rise on $40
showed p_1 = p_0 (r + 1), then p_1 = 46.0)."""

from __future__ import annotations

import json

import pytest
from sympy import Rational, sqrt, symbols

from app.services.formal.answer import answer_of
from app.services.formal.problem import Asked, FormalProblem, Given, PercentageChange, Unknown
from app.services.formal.solve import solve_formal
from app.services.formal.working import _plugged_rows

p1, p0, r, v, u, a, t, g, h, f, f1, f2 = symbols("p_1 p_0 r v u a t g h F F_1 F_2")


@pytest.mark.parametrize(
    ("lhs", "rhs", "values", "rows"),
    [
        (
            p1,
            p0 * (r + 1),
            {p0: 40.0, r: 0.15},
            (r"p_{1} = 40 \times \left(0.15 + 1\right)", r"p_{1} = 40 \times 1.15"),
        ),
        (v, u + a * t, {u: 2.0, a: 3.0, t: 4.0}, (r"v = 3 \times 4 + 2", "v = 12 + 2")),
        (
            h,
            v**2 / (2 * g),
            {v: 20.0, g: 9.81},
            (r"h = \frac{20^{2}}{2 \times 9.81}", r"h = \frac{400}{19.62}"),
        ),
        (
            v,
            u - g * t,
            {u: -5.0, g: 9.81, t: 2.0},
            (r"v = - 9.81 \times 2 + \left(-5\right)", "v = -19.62 - 5"),
        ),
        (
            f,
            sqrt(f1**2 + f2**2),
            {f1: 10.0, f2: 3.0},
            (r"F = \sqrt{10^{2} + 3^{2}}", r"F = \sqrt{109}"),
        ),
        # One step only: the product of two givens is the result's own row.
        (v, a * t, {a: 3.0, t: 4.0}, (r"v = 3 \times 4",)),
        # A side still holding an unknown is shown with the givens in, nothing worked out.
        (Rational(1, 2) * v * t, h, {h: 10.0, t: 2.0}, (r"\frac{2 \times v}{2} = 10",)),
    ],
)
def test_the_formula_is_shown_with_its_values_then_worked(lhs, rhs, values, rows) -> None:
    assert _plugged_rows(lhs, rhs, values) == rows


def test_a_rise_in_price_shows_the_values_before_the_answer() -> None:
    question = (
        "A video game originally costs $40, and the price increases by 15%. "
        "What is the new price of the game?"
    )
    problem = FormalProblem(
        givens=[
            Given(symbol="old", value="40", unit="currency:$", quote="$40"),
            Given(symbol="rate", value="15", unit="%", quote="15%"),
        ],
        unknowns=[Unknown(symbol="new", unit="currency:$")],
        asked=[Asked(symbol="new", unit="currency:$", answer=46)],
        relations=[
            PercentageChange(
                kind="percentage_change",
                before="old",
                after="new",
                rate="rate",
                direction="increase",
                quote="increases by 15%",
            ),
        ],
    )
    answer = answer_of(json.loads(solve_formal(problem.model_dump_json(), question)))
    assert answer is not None and answer.values[0].value == pytest.approx(46)
    assert answer.working is not None
    rows = answer.working.substitutions
    assert any("40" in row and "0.15" in row for row in rows), rows
    assert rows[-1].endswith(r"\$46.00"), rows
