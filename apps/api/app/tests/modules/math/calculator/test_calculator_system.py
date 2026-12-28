"""Equations solved together on the calculator page."""

import pytest

from app.modules.math.calculator.answer import calculate
from app.modules.math.solve import together


def _cases(*rows: str) -> str:
    return r"$\begin{cases}" + r"\\".join(rows) + r"\end{cases}$"


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        (("x+y=5", "x-y=1"), r"x = 3,\quad y = 2"),
        (("2x+3y=7", "x=2"), r"x = 2,\quad y = 1"),
        ((r"\frac{x}{2}+y=4", "x-y=1"), r"x = \frac{10}{3},\quad y = \frac{7}{3}"),
        (("0.5x+y=2.25", "x-y=0"), r"x = 1.5,\quad y = 1.5"),
        (("x+y+z=6", "x-y=0", "z=2"), r"x = 2,\quad y = 2,\quad z = 2"),
        (("x+y=5", "x-y=1", "x=3"), r"x = 3,\quad y = 2"),
        (("x²+y²=1", "x+y=1"), r"(x, y) = (0, 1),\quad (1, 0)"),
        (("x_{1}+y_{1}=5", "x_{1}-y_{1}=1"), r"x_{1} = 3,\quad y_{1} = 2"),
        ((r"\alpha+y=5", r"\alpha-y=1"), r"\alpha = 3,\quad y = 2"),
        (("xy=6", "x+y=5"), r"(x, y) = (2, 3),\quad (3, 2)"),
    ],
)
def test_a_system_is_solved(rows, expected):
    draft = _cases(*rows)
    # A closing = asks for the value, as a calculator's = key does.
    for asked in (draft, draft + "=", draft[:-1] + "=$", draft[:-1] + r"=\ $"):
        answer = calculate(asked)
        assert answer is not None
        assert (answer.kind, answer.latex) == ("value", expected)


@pytest.mark.parametrize(
    ("rows", "kind"),
    [
        (("x+y=5", "x+y=6"), "no_solution"),
        (("x=1", "x=2"), "no_solution"),
        (("x^{2}+y=1", "x^{2}+y=2"), "no_solution"),
        (("x+y=5", "2x+2y=10"), "infinite"),
        (("x^{2}+y^{2}=1", "x+y=5"), "no_real_solution"),
        (("y=x^{2}", "2y=2x^{2}"), "infinite"),
        (("x=0", "xy=0"), "infinite"),
    ],
)
def test_a_system_without_one_answer_says_so(rows, kind):
    answer = calculate(_cases(*rows))
    assert answer is not None
    assert (answer.kind, answer.latex) == (kind, "")


@pytest.mark.parametrize(
    "rows",
    [
        ("x+y=5", ""),
        ("x+y=5",),
        ("x+y<5", "x=1"),
        ("x+y=5=z", "x=1"),
        ("x+a=2", "x-b=1"),  # four letters, two equations
        ("x-x+y=2", "y=2"),  # x can be anything
        (r"\sin(x)=1", "y=2"),
        (r"\frac{x}{x}+y=1", "x-y=0"),  # its x is not 0
        (r"\frac{1}{x}x+y=1", "x-y=0"),
        ("x=1", "y=2", "z=3", "x+y=3"),
    ],
)
def test_a_system_it_cannot_be_sure_of_shows_nothing(rows):
    assert calculate(_cases(*rows)) is None


def test_roots_of_roots_are_given_up_before_they_are_checked(monkeypatch):
    """The check took 22 seconds, for an answer too long to show."""
    monkeypatch.setattr(together, "_may_be_real", lambda _: pytest.fail("checked"))
    assert calculate(_cases("x^{2}+xy+y^{2}=7", "y=x^{2}-1")) is None


def test_a_system_beside_something_else_shows_nothing():
    assert calculate(_cases("x+y=5", "x-y=1") + "+1") is None


def test_the_equals_key_pressed_in_the_last_row_asks_for_the_answer():
    answer = calculate(_cases("{x+y=5}", "{x-y=1=}"))
    assert answer is not None
    assert answer.latex == r"x = 3,\quad y = 2"
    assert calculate(_cases("{x+y=5=}", "{x-y=1}")) is None


def test_a_root_a_square_cancels_is_still_a_root():
    """``sqrt(x)^2 + y = -2`` with ``x = y`` was -1, where the root is not real."""
    for root in (r"\sqrt{x}^{2}", "{x^{0.5}}^{2}"):
        assert calculate(_cases(root + "+y=-2", "x-y=0")) is None


def test_the_keypads_boxed_rows_are_read():
    answer = calculate(_cases("{x+y=5}", "{x-y=1}"))
    assert answer is not None
    assert answer.latex == r"x = 3,\quad y = 2"
    assert calculate(_cases("{x+y=5}", "{}")) is None
