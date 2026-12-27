"""A Taylor series is read with every word after the function, or left to the model: "e^x to
order 3" was certified "o t + o t x + ...", and "ln(x) around 1" was expanded about 0
(2026-12-26)."""

import pytest
from sympy import Symbol, series, simplify

from app.modules.math.solve.parse import parse_expression
from app.modules.math.solve.school_ops import taylor_series
from app.modules.math.tools.extract import extract_math_intent


@pytest.mark.parametrize(
    ("text", "function", "order", "centre"),
    [
        ("taylor series of e^x to order 3", "e^x", 3, "0"),
        ("taylor series of e^x up to order 3", "e^x", 3, "0"),
        ("taylor series of e^x of degree 3", "e^x", 3, "0"),
        ("taylor series of e^x to the 3rd order", "e^x", 3, "0"),
        ("third order taylor series of e^x", "e^x", 3, "0"),
        ("maclaurin series of cos x up to x^4", "cos x", 4, "0"),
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
        "three-term taylor series of e^x",
        "Find the Taylor series of e^s to order 3",
        "taylor series of sin(t) to order 3",
        "Find the first 100 terms of the Maclaurin series of e^x",
        "Find the coefficient of x^3 in the Maclaurin series of e^x",
        "maclaurin series of e^x at x = 2",
        "taylor series of e^x to impress my teacher",
    ],
)
def test_a_word_it_does_not_know_leaves_it_to_the_model(text: str) -> None:
    intent = extract_math_intent(text)
    assert intent is None or intent.operation != "taylor"


def test_a_series_about_pi_is_the_polynomial_there() -> None:
    x = Symbol("x")
    shown = parse_expression(taylor_series("sin(x)", "x", "pi", 3).latex, ["x"])
    centre = parse_expression("pi", ["x"])
    worked = series(parse_expression("sin(x)", ["x"]), x, centre, 4).removeO()
    assert simplify(shown - worked) == 0


@pytest.mark.parametrize(
    ("text", "worked"),
    [
        ("taylor series of ln(x) around 1 to 2 terms", "(x-1) - (x-1)^2/2"),
        ("taylor series of e^x at x = 2 to 2 terms", "e^2 + e^2*(x-2)"),
        ("Find 4 terms of the Maclaurin series of e^x", "1 + x + x^2/2 + x^3/6"),
        ("Find the first four terms of the Maclaurin series of e^x", "1 + x + x^2/2 + x^3/6"),
        ("first three non-zero terms of the maclaurin series of cos x", "1 - x^2/2 + x^4/24"),
        ("maclaurin series of sin x to 3 terms", "x - x^3/6 + x^5/120"),
        ("taylor series of x^2 to 4 terms", "x^2"),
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
