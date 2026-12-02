"""A fraction typed with a slash beside a division sign is one number (maths QA round,
2026-12-02): "Evaluate (3/4 ÷ 9/16) times 2 1/2" was a checked 5/384 and "2 ÷ 1/4" a checked 1/2.
"""

from __future__ import annotations

import pytest
from sympy import Rational, Symbol, sympify

from app.modules.math.match.arithmetic import bare_arithmetic_expr
from app.modules.math.solve.parse import parse_expression
from app.modules.math.solve.typed_fractions import group_divided_fractions


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("3/4 ÷ 9/16", Rational(4, 3)),
        ("(3/4 ÷ 9/16) × 2 1/2", Rational(10, 3)),
        ("2 ÷ 1/4", 8),
        ("2 ÷ 1 1/2", Rational(4, 3)),
        ("5/6 ÷ 2/3 + 1/2", Rational(7, 4)),
        ("3/4 \\div 9/16", Rational(4, 3)),
        ("3/4\\div9/16", Rational(4, 3)),
        ("(1/2) ÷ (1/4)", 2),
        # No division sign: the slash is the parser's own division, as before.
        ("100/5/2", 10),
        ("12 ÷ 3 × 2", 8),
        # A spaced slash is an operator, left to right.
        ("12 ÷ 3 / 4", 1),
        # A power's base, a decimal and a letter's fraction keep the parser's order.
        ("1/2^3 ÷ 2", Rational(1, 16)),
        ("2/3 ^ 2 ÷ 1", Rational(2, 9)),
        ("2/3**2 ÷ 1", Rational(2, 9)),
        # An exponent's first number keeps its order whatever the line divides (review).
        ("2**1/2 ÷ 4", Rational(1, 4)),
        ("2 ^ 1/2 ÷ 4", Rational(1, 4)),
        # A root or a function takes the numerator alone (review, #2687).
        ("√16/4 ÷ 2", Rational(1, 2)),
        ("\\sqrt 16/4 \\div 2", Rational(1, 2)),
        # An operator command ends a fraction; a name command keeps the order.
        ("2\\div 1/4\\times 2", 16),
        ("0.5/2 ÷ 2", Rational(1, 8)),
    ],
)
def test_parse_reads_typed_fraction_beside_division(text: str, value: float) -> None:
    assert abs(float(parse_expression(text, [])) - float(value)) < 1e-12


def test_parse_keeps_letter_fraction_order() -> None:
    x = Symbol("x")
    assert parse_expression("x/2 ÷ 3", ["x"]) == x / 6


@pytest.mark.parametrize(
    ("message", "value"),
    [
        ("Evaluate (3/4 ÷ 9/16) × 2 1/2.", Rational(10, 3)),
        ("what is 3/4 divided by 9/16", Rational(4, 3)),
        ("Evaluate 2 ÷ 1/4", 8),
        ("calculate 5/6 ÷ 2/3 + 1/2", Rational(7, 4)),
    ],
)
def test_arithmetic_reads_typed_fraction_beside_division(message: str, value: object) -> None:
    expr = bare_arithmetic_expr(message)
    assert expr is not None
    assert sympify(expr.replace("^", "**")) == value


@pytest.mark.parametrize(
    "text",
    ["3/4 + 9/16", "9/7/2026", "x/2 + 1/3", "(3/4) ÷ 2"],
)
def test_group_leaves_text_without_a_division_sign_or_already_grouped(text: str) -> None:
    assert group_divided_fractions(text) == text
