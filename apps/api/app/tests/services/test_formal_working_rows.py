"""A rebuilt working shows the values written into its formula, then the arithmetic, then the
result: it never jumps from a formula to its answer (live chat, 2026-12-17: a 15% rise on $40
showed p_1 = p_0 (r + 1), then p_1 = 46.0)."""

from __future__ import annotations

import json

import pytest
from sympy import Rational, cos, exp, sqrt, symbols

from app.services.formal.answer import answer_of
from app.services.formal.problem import Asked, FormalProblem, Given, PercentageChange, Unknown
from app.services.formal.solve import solve_formal
from app.services.formal.working import _number, _plugged_rows

p1, p0, r, v, u, a, t, g, h, f, f1, f2 = symbols("p_1 p_0 r v u a t g h F F_1 F_2")
n, n0, k, x, b, fx, theta = symbols("N N_0 k x b F_x theta")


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
        # Review of #3115: a decay keeps its exponential, a negative coefficient is a sign, a
        # cube root stays a root.
        (
            n,
            n0 * exp(-k * t),
            {n0: 80.0, k: 0.2, t: 10.0},
            (r"N = 80 \times e^{- 0.2 \times 10}", r"N = 80 \times 0.135335"),
        ),
        (
            x,
            -k * (a - b),
            {k: 200.0, a: 0.3, b: 0.1},
            (r"x = - 200 \times \left(0.3 - 0.1\right)", r"x = -200 \times 0.2"),
        ),
        (
            x,
            (a + b) ** Rational(1, 3),
            {a: 20.0, b: 7.0},
            (r"x = \sqrt[3]{20 + 7}", r"x = \sqrt[3]{27}"),
        ),
    ],
)
def test_the_formula_is_shown_with_its_values_then_worked(lhs, rhs, values, rows) -> None:
    names = {symbol: _number(value) for symbol, value in values.items()}
    assert _plugged_rows(lhs, rhs, values, names) == rows


def test_an_angle_given_in_degrees_is_written_in_degrees() -> None:
    rows = _plugged_rows(
        fx, f * cos(theta), {f: 10.0, theta: 0.5235987756}, {f: "10", theta: r"30^{\circ}"}
    )
    assert rows[0] == r"F_{x} = 10 \times \cos{\left(30^{\circ} \right)}"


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


@pytest.mark.parametrize(
    ("question", "givens", "equation", "unknown", "shown"),
    [
        (
            "A 10 N force acts at 30° to the ground. Find its horizontal part.",
            [("F", "10", "N", "10 N"), ("theta", "30", "degree", "30°")],
            "F_x = F*cos(theta)",
            ("F_x", "N", 8.66),
            r"\cos{\left(30^{\circ} \right)}",
        ),
        (
            "The angles of a triangle add up to 180°. Two are 50° and 60°. Find the third.",
            [
                ("A", "50", "degree", "50°"),
                ("B", "60", "degree", "60°"),
                ("S", "180", "degree", "180°"),
            ],
            "C = S - A - B",
            ("C", "degree", 70),
            r"50^{\circ}",
        ),
    ],
)
def test_an_angle_in_degrees_is_written_in_degrees(
    question, givens, equation, unknown, shown
) -> None:
    problem = FormalProblem(
        givens=[Given(symbol=s, value=v, unit=u, quote=q) for s, v, u, q in givens],
        unknowns=[Unknown(symbol=unknown[0], unit=unknown[1])],
        asked=[Asked(symbol=unknown[0], unit=unknown[1], answer=unknown[2])],
        equations=[equation],
    )
    answer = answer_of(json.loads(solve_formal(problem.model_dump_json(), question)))
    assert answer is not None and answer.working is not None
    rows = answer.working.substitutions
    assert any(shown in row for row in rows), rows
    # No row works a degree out in radians.
    assert not any("0.52359878" in row or "0.87266463" in row for row in rows), rows


@pytest.mark.parametrize(
    ("question", "givens", "equation", "unknown", "kept", "gone"),
    [
        (
            "A siren gives 900 Hz and drives away at 25 m/s; sound travels at 335 m/s. "
            "What frequency is heard?",
            [
                ("f_s", "900", "Hz", "900 Hz"),
                ("v_s", "25", "m/s", "25 m/s"),
                ("v", "335", "m/s", "335 m/s"),
            ],
            "f_o = f_s*v/(v + v_s)",
            ("f_o", "Hz", 837.5),
            (),
            ("1 / s", "1/s"),
        ),
        (
            "A 12 N force pushes a box 50 cm. How much work does it do?",
            [("F", "12", "N", "12 N"), ("d", "50", "cm", "50 cm")],
            "W = F*d",
            ("W", "J", 6),
            (r"0.5\, \mathrm{m}",),
            ("kg",),
        ),
    ],
)
def test_a_given_is_converted_only_when_its_number_changes(
    question, givens, equation, unknown, kept, gone
) -> None:
    problem = FormalProblem(
        givens=[Given(symbol=s, value=v, unit=u, quote=q) for s, v, u, q in givens],
        unknowns=[Unknown(symbol=unknown[0], unit=unknown[1])],
        asked=[Asked(symbol=unknown[0], unit=unknown[1], answer=unknown[2])],
        equations=[equation],
    )
    answer = answer_of(json.loads(solve_formal(problem.model_dump_json(), question)))
    assert answer is not None and answer.working is not None
    rows = " ".join(answer.working.givens)
    assert all(text in rows for text in kept), answer.working.givens
    assert not any(text in rows for text in gone), answer.working.givens
