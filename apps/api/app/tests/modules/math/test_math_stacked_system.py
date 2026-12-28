"""Equations stacked on the math keyboard, sent to the chat."""

import pytest

from app.modules.math.tools.extract import extract_math_intent, is_declined
from app.modules.math.tools.keyboard_notation import keyboard_math_to_plain


def _stacked(*rows: str) -> str:
    return r"$\begin{cases}" + r"\\".join(rows) + r"\end{cases}$"


@pytest.mark.parametrize("ask", ["", "solve "])
@pytest.mark.parametrize(
    "rows",
    [("{x+y=5}", "{x-y=1}"), ("x+y=5", "x-y=1"), (r"{\frac{x}{2}+y=4}", "{x-y=1}", "{z=2}")],
)
def test_a_stacked_system_is_read_as_a_system(ask, rows):
    intent = extract_math_intent(ask + _stacked(*rows))
    assert intent is not None
    assert intent.kind == "system"
    assert len(intent.system_equations) == len(rows)


@pytest.mark.parametrize("between", ["\n", " ", " and ", ", "])
def test_two_systems_are_not_solved_as_one(between):
    two = _stacked("{x+2y=4}", "{3x-y=5}") + between + _stacked("{a+b=2}", "{a-b=0}")
    assert is_declined(extract_math_intent(two))


def test_a_function_in_pieces_is_no_system():
    pieces = _stacked("x & x>0", "-x & x<0")
    assert keyboard_math_to_plain(pieces).count(",") == 0
