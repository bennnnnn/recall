"""A derivative written as d/dx and asked at a point: its value there, never the letters
cancelled ("d/dx x^2 at x = 2" was certified 8, and ``\\frac{d}{dx}x^{2}`` 2; 2026-12-26)."""

import pytest

from app.core.config import get_settings
from app.modules.math.solve.parse import parse_expression
from app.modules.math.tools.block import verified_block
from app.modules.math.tools.extract import extract_math_intent
from app.services.solving import SolveServiceError


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (r"$\frac{d}{dx}x^{2}$ at x = 2", "4"),
        (r"Find $\frac{d}{dx}(x^3+2x)$ at x = 2", "14"),
        ("d/dx x^2 at x = 2", "4"),
        (r"$\frac{d^2}{dx^2}x^{3}$ at x = 2", "12"),
        # No reader has these, so the model answers them.
        (r"$\frac{d}{dx}x^{2}$ when x = 2", None),
        (r"Evaluate $\frac{d}{dx}x^{2}$ for x = 2", None),
    ],
)
def test_a_derivative_at_a_point_is_its_value_there(text: str, answer: str | None) -> None:
    intent = extract_math_intent(text)
    block = intent and verified_block(intent, get_settings())
    assert (block.canonical_answer if block else None) == answer


@pytest.mark.parametrize(
    "written",
    [
        "d/dx x^2",
        r"\frac{d}{dx}x^2",
        r"\frac{dy}{dx}",
        r"\frac{d^{2}y}{dx^{2}}",
        "((d)/(dx))x^2",
        "((d^(2))/(dx^(2)))x^3",
        "3((d)/(dx))x^2",
        "Dy/dx",
        "D/dx x^3",
        "(d^2y)/(dx^2)",
        "((d^2y)/(dx^2))",
        "d÷dx x^2",
        "d∕dx x^2",
        "d⁄dx x^2",
    ],
)
def test_a_derivative_is_never_read_as_letters(written: str) -> None:
    with pytest.raises(SolveServiceError):
        parse_expression(written, ["x", "y"])


@pytest.mark.parametrize(
    ("text", "right"),
    [
        (r"$\frac{d}{dx}x^{2}=12$", "x = 6"),
        (r"Solve $\frac{d}{dx}(x^{3})=12$", r"x = -2 \text{ or } x = 2"),
        ("Dy/dx = 2x", None),
        ("Dy/dx = x/y", None),
        ("solve (d^2y)/(dx^2) = 6", None),
        ("d÷dx x² at x = 2", "4"),
        ("d∕dx x² at x = 2", "4"),
        ("d⁄dx x² at x = 2", "4"),
    ],
)
def test_a_keyboard_derivative_gets_no_wrong_answer(text: str, right: str | None) -> None:
    """Review of #3267: the keyboard's form was still solved as letters, x = 12 and 8."""
    intent = extract_math_intent(text)
    block = intent and verified_block(intent, get_settings())
    assert (block.canonical_answer if block else None) in (None, right)


def test_a_letter_d_is_still_a_letter() -> None:
    assert str(parse_expression(r"\frac{d}{2}+d", ["d"])) == "3*d/2"
    assert str(parse_expression("(a-d)/(d+x)", ["a", "d", "x"])) == "(a - d)/(d + x)"
    assert str(parse_expression("d/(2x)", ["d", "x"])) == "d/(2*x)"
    assert str(parse_expression("d/(dx+1)", ["d", "x"])) == "d/(d*x + 1)"
    assert str(parse_expression("d/(d(x+1))", ["d", "x"])) == "1/(x + 1)"
    assert str(parse_expression(r"\frac{d}{dx+1}", ["d", "x"])) == "d/(d*x + 1)"
    assert str(parse_expression("(a+d)/(dx)", ["a", "d", "x"])) == "(a + d)/(d*x)"
