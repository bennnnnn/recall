import pytest
import sympy as sp

from app.modules.math.solve.parse import parse_expression


@pytest.mark.parametrize(
    ("typed", "value"),
    [
        (r"2^-3\frac{1}{2}", sp.Rational(1, 16)),
        ("2^-3½", sp.Rational(1, 16)),
        (r"2^--3\frac{1}{2}", sp.Integer(4)),
        ("2^3½", sp.Integer(4)),
        ("5-3½", sp.Rational(3, 2)),
        (r"-3\frac{1}{2}", sp.Rational(-7, 2)),
    ],
)
def test_a_signed_power_takes_no_fraction_after_it(typed: str, value: sp.Expr) -> None:
    assert sp.simplify(parse_expression(typed) - value) == 0
