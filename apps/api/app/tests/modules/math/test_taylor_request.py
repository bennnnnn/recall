"""A Taylor series is read with every word after the function, or left to the model: "e^x to
order 3" was certified "o t + o t x + ...", and "ln(x) around 1" was expanded about 0
(2026-12-26)."""

import time

import pytest
from sympy import simplify

from app.modules.math.schemas import is_declined
from app.modules.math.solve.parse import parse_expression
from app.modules.math.solve.school_ops import taylor_series
from app.modules.math.tools.extract import extract_math_intent
from app.modules.math.tools.school.calculus import _extract_taylor_or_ode
from app.services.solving import SolveServiceError


@pytest.mark.parametrize(
    ("text", "function", "order", "centre"),
    [
        ("taylor series of e^x to order 3", "e^x", 3, "0"),
        ("taylor series of e^x up to order 3", "e^x", 3, "0"),
        ("taylor series of e^x of degree 3", "e^x", 3, "0"),
        ("taylor series of e^x to the 3rd order", "e^x", 3, "0"),
        ("third order taylor series of e^x", "e^x", 3, "0"),
        ("Find the Taylor series of E^x at 0 order 3", "E^x", 3, "0"),
        ("What is the Maclaurin series for sin x up to x^5?", "sin x", 5, "0"),
        ("maclaurin series of cos x up to x^4", "cos x", 4, "0"),
        ("Find the Taylor series of e^x at 1 to order 3 please", "e^x", 3, "1"),
        ("taylor series of e^x up to order 3 with steps", "e^x", 3, "0"),
        ("Find the taylor series of sin(x)!", "sin(x)", 5, "0"),
        ("Find the Maclaurin series of e^x up to x^3, step-by-step", "e^x", 3, "0"),
        ("taylor series of e^x to order 3, show me the steps", "e^x", 3, "0"),
        ("taylor series of e^x to order 3 and show all steps", "e^x", 3, "0"),
        ("taylor series of e^x to order 3 step by step please", "e^x", 3, "0"),
        ("taylor series of e^x to order 3 and explain", "e^x", 3, "0"),
        ("can u help me find the taylor series of e^x to order 3 pls", "e^x", 3, "0"),
        ("What's the Maclaurin series of e^x up to x^3?", "e^x", 3, "0"),
        ("Could you find the Taylor series of e^x at 0 order 3?", "e^x", 3, "0"),
        ("taylor series of ln(x) around 1 to order 3", "ln(x)", 3, "1"),
        ("taylor series of ln(x) centered at 1 to order 3", "ln(x)", 3, "1"),
        ("taylor series of ln(x) centred at 1 to order 3", "ln(x)", 3, "1"),
        ("Find the third-order Taylor polynomial of e^x", "e^x", 3, "0"),
        ("taylor series of ln(x) about x = 1 to order 3", "ln(x)", 3, "1"),
        ("taylor series of e^x at x = -1 to order 2", "e^x", 2, "-1"),
        ("taylor series of sin x at pi to order 3", "sin x", 3, "pi"),
    ],
)
def test_a_series_is_read_whole(text: str, function: str, order: int, centre: str) -> None:
    intent = extract_math_intent(text)
    assert intent is not None and intent.operation == "taylor"
    assert (intent.expr, intent.taylor_n, intent.limit_point) == (function, order, centre)


@pytest.mark.parametrize(
    "text",
    [
        "taylor series of e^x for x near 0 to order 2",
        "taylor series of e^x to order 0",
        "taylor series of e^x to 0 terms",
        "three-term taylor series of e^x",
        "Find the Taylor series of e^s to order 3",
        "taylor series of sin(t) to order 3",
        "Find the third-order Taylor polynomial of sin(θ)",
        "Find the third-order Taylor polynomial of sin(theta)",
        "What is the radius of convergence of the Maclaurin series of 1/(1-x)?",
        "Find the error bound of the third-order Taylor polynomial of e^x",
        "Find the integral of the maclaurin series of sin x",
        "taylor series of e^x at 0 and at 1",
        "taylor series of e^x to order 3 and to order 5",
        "Find the first 100 terms of the Maclaurin series of e^x",
        "Find the coefficient of x^3 in the Maclaurin series of e^x",
        "maclaurin series of e^x at x = 2",
        "taylor series of e^x to impress my teacher",
        "Find the Maclaurin series of e^x and x^3",
        "taylor series of x^3!",
        "Find the first three terms of the third-order Taylor polynomial of sin x",
    ],
)
def test_a_word_it_does_not_know_leaves_it_to_the_model(text: str) -> None:
    intent = extract_math_intent(text)
    assert intent is None or intent.operation != "taylor"


@pytest.mark.parametrize(
    ("text", "worked"),
    [
        ("taylor series of ln(x) around 1 to 2 terms", "(x-1) - (x-1)^2/2"),
        ("taylor series of e^x at x = 2 to 2 terms", "e^2 + e^2*(x-2)"),
        ("Find 4 terms of the Maclaurin series of e^x", "1 + x + x^2/2 + x^3/6"),
        ("Find the first four terms of the Maclaurin series of e^x", "1 + x + x^2/2 + x^3/6"),
        ("first three non-zero terms of the maclaurin series of cos x", "1 - x^2/2 + x^4/24"),
        ("taylor series of sin x at pi to 2 terms", "-(x-pi) + (x-pi)^3/6"),
        ("maclaurin series of sin x to 3 terms", "x - x^3/6 + x^5/120"),
        ("taylor series of x^2 to 4 terms", "x^2"),
        ("maclaurin series of sin(x^2) to 1 terms", "x^2"),
        ("taylor series of x^40 to 2 terms", "x^40"),
        ("taylor series of 5 at 0 to 3 terms", "5"),
        ("Find the first 2 terms of the Maclaurin series of e^x/3!", "1/6 + x/6"),
        ("Find the first 2 terms of the Maclaurin series of e^x!", "1 + x"),
    ],
)
def test_the_terms_asked_for_are_counted_from_the_centre(text: str, worked: str) -> None:
    """Review of #3268: two terms of ln x about 1 gave x - 1, and a count before was ignored."""
    intent = extract_math_intent(text)
    assert intent is not None and intent.operation == "taylor" and intent.expr
    shown = taylor_series(
        intent.expr,
        "x",
        intent.limit_point or "0",
        intent.taylor_n or 5,
        nonzero_terms=intent.combo_n,
    )
    assert simplify(parse_expression(shown.latex, ["x"]) - parse_expression(worked, ["x"])) == 0


@pytest.mark.parametrize(
    ("function", "terms"),
    [
        ("1/x", None),
        ("log(x)", None),
        ("sqrt(x)", None),
        ("cos(x^2)", 12),
        ("abs(x)", None),
        ("abs(x)^7*exp(x)", 2),
        ("sqrt(x^2)", None),
        ("log(x-1)", None),
        ("x^7*log(x)", 2),
    ],
)
def test_no_series_or_too_long_a_one_is_not_certified(function: str, terms: int | None) -> None:
    """Review of #3268: 1/x about 0 was its own Taylor polynomial, 12 terms were 8."""
    with pytest.raises(SolveServiceError):
        taylor_series(function, "x", "0", 3, nonzero_terms=terms)


@pytest.mark.parametrize("slope", ["dy/dx", "dy / dx"])
def test_an_equation_solved_by_a_series_is_left_to_the_model(slope: str) -> None:
    """Review of #3268: its dy/dx and y(0) were read as a system, with "no solution"."""
    intent = extract_math_intent(
        "Use a third-degree Taylor polynomial to approximate the solution of "
        f"{slope} = x^2 + y, y(0) = 1"
    )
    assert intent is not None and is_declined(intent)


def test_taylor_may_be_a_name() -> None:
    intent = extract_math_intent("Taylor differentiates the polynomial y = x^3 - 2x. Find dy/dx.")
    assert intent is not None and not is_declined(intent)


def test_a_series_about_a_centre_is_shown_in_powers_from_it() -> None:
    shown = taylor_series("ln(x)", "x", "1", 2).latex
    assert shown == r"\left(x - 1\right) - \frac{\left(x - 1\right)^{2}}{2}"


@pytest.mark.wall_clock
def test_a_long_run_of_spaces_is_read_at_once() -> None:
    """Review of #3268: 16,000 of them took 22 seconds."""
    started = time.perf_counter()
    _extract_taylor_or_ode("taylor series of x" + " " * 16_000 + "y")
    assert time.perf_counter() - started < 1
