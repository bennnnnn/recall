import pytest
import sympy as sp

from app.modules.math.solve.parse import parse_expression

x = sp.Symbol("x")


@pytest.mark.parametrize(
    ("typed", "value"),
    [
        (r"2^-3\frac{1}{2}", sp.Rational(1, 16)),
        ("2^-3½", sp.Rational(1, 16)),
        (r"2^--3\frac{1}{2}", sp.Integer(4)),
        ("2^3½", sp.Integer(4)),
        ("5-3½", sp.Rational(3, 2)),
        (r"-3\frac{1}{2}", sp.Rational(-7, 2)),
        # A letter after it is a factor of the whole number.
        (r"7\frac{1}{3}x", sp.Rational(22, 3) * x),
        ("2½x", sp.Rational(5, 2) * x),
        ("2½(x+1)", sp.Rational(5, 2) * (x + 1)),
        (r"2\frac{4}{3}x", sp.Rational(8, 3) * x),
        (r"44\frac{2}{2}4", sp.Integer(176)),
        (r"2\frac{1}{2}\times 3", sp.Rational(15, 2)),
        (r"2\frac{4}{3}\times 3", sp.Integer(10)),  # as before a + too
        (r"x^2\frac{1}{2}", x**2 / 2),
    ],
)
def test_a_signed_power_takes_no_fraction_after_it(typed: str, value: sp.Expr) -> None:
    assert sp.simplify(parse_expression(typed) - value) == 0
