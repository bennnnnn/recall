"""The option of a practice card that says a verified maths answer in a form of its own
(``math.card_options``), and a balance's coefficients (``chemistry.card_options``)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chemistry.card_options import option_holding as coefficients_holding
from app.modules.math.card_options import option_holding
from app.services.solving import VerifiedMathBlock

_PARTS = (
    "$-x \\sin x + \\cos x + C$",
    "$x \\sin x + \\cos x + C$",
    "$x \\sin x - \\cos x + C$",
    "$x \\cos x - \\sin x + C$",
)


def _block(answer: str, *, antiderivative: bool = False) -> VerifiedMathBlock:
    return VerifiedMathBlock(text="", canonical_answer=answer, antiderivative=antiderivative)


@pytest.mark.parametrize(
    ("answer", "options", "antiderivative", "expected"),
    [
        # kebede#140: SymPy's own spelling against the card's.
        ("x \\sin{\\left(x \\right)} + \\cos{\\left(x \\right)} + C", _PARTS, True, 1),
        # An antiderivative shifted by a constant is the same one.
        ("\\frac{x^{2}}{2} + C", ("$x^2 + C$", "$\\frac{x^2 + 1}{2} + C$", "$2x + C$"), True, 1),
        # A derivative: equal expressions.
        (
            "6 x \\sin{\\left(x \\right)} + 3 x^{2} \\cos{\\left(x \\right)}",
            ("$6x \\cos x$", "$6x \\sin x + 3x^2 \\cos x$", "$3x^2 \\cos x$"),
            False,
            1,
        ),
        # Two options of one value: a question of form, never settled here.
        (
            "\\left(x - 2\\right) \\left(x - 3\\right)",
            ("$(x-2)(x-3)$", "$x^2 - 5x + 6$", "$(x+2)(x+3)$"),
            False,
            None,
        ),
        # An option in words: no verdict.
        (
            "x \\sin{\\left(x \\right)} + \\cos{\\left(x \\right)} + C",
            (*_PARTS[:3], "None of these"),
            True,
            None,
        ),
        # No option equal: no verdict (that none is right is never said from a reading).
        ("x \\sin{\\left(x \\right)} + C", _PARTS, True, None),
        # A plain number is a value: ``quiz_values`` compares it.
        ("6", ("$6$", "$0$", "$9$"), False, None),
    ],
)
def test_the_one_option_equal_to_the_answer(
    answer: str, options: tuple[str, ...], antiderivative: bool, expected: int | None
) -> None:
    block = _block(answer, antiderivative=antiderivative)
    assert option_holding(block, options) == expected


def _balance(answer: str, op: str = "balance") -> Any:
    return SimpleNamespace(canonical_answer=answer, intent=SimpleNamespace(chemistry_op=op))


@pytest.mark.parametrize(
    ("block", "options", "expected"),
    [
        # kebede#20.
        (_balance("4 Al + 3 O2 -> 2 Al2O3"), ("3, 2, 4", "2, 2, 2", "1, 1, 1", "4, 3, 2"), 3),
        (_balance("2 H2 + O2 -> 2 H2O"), ("2:1:2", "1:1:1", "2:2:1"), 0),
        # Another operation's answer, or options that are no coefficients: no verdict.
        (_balance("4 Al + 3 O2 -> 2 Al2O3", op="molar_mass"), ("4, 3, 2", "1, 1, 1"), None),
        (_balance("4 Al + 3 O2 -> 2 Al2O3"), ("4 Al", "3 O2"), None),
        # A count that is not the equation's species: none holds it.
        (_balance("4 Al + 3 O2 -> 2 Al2O3"), ("4, 3", "2, 1"), None),
    ],
)
def test_a_balances_coefficients(
    block: Any, options: tuple[str, ...], expected: int | None
) -> None:
    assert coefficients_holding(block, options) == expected
