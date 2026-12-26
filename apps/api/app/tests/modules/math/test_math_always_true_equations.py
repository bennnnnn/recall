"""An equation true for every value, or for none, gets its working and not only a verdict."""

import pytest

from app.core.config import Settings
from app.modules.math.schemas import EquationInput
from app.modules.math.solve.key_steps import equation_key_steps
from app.modules.math.solve.parse import parse_equation
from app.modules.math.tools.block import _build_verified_block
from app.modules.math.tools.extract import extract_math_intent


@pytest.mark.parametrize(
    ("lhs", "rhs", "variable", "steps"),
    [
        ("y+y", "2y", "y", [("Subtract", "2 y - 2 y"), ("True for every value of $y$", "0 = 0")]),
        ("x+1", "x", "x", [("Subtract", "x + 1 - x"), ("Never true, whatever $x$ is", "1 = 0")]),
        (
            "3(x-1)",
            "3x+4",
            "x",
            [
                ("Subtract", "3 x - 3 - 3 x"),
                ("Never true, whatever $x$ is", "-3 = 4"),
            ],
        ),
        (
            "(x+1)^2",
            "x^2+2x+1",
            "x",
            [
                ("Expand", "x^{2} + 2 x + 1 = x^{2} + 2 x + 1"),
                ("Subtract", "= x^{2} + 2 x + 1 - \\left(x^{2} + 2 x\\right)"),
                ("True for every value of $x$", "1 = 1"),
            ],
        ),
        (
            "(x+1)^2-x^2-2x",
            "1",
            "x",
            [("Expand", "1 = 1"), ("True for every value of $x$", "1 = 1")],
        ),
        # The constants agree only once simplified (review of #3257): never "Never true".
        (
            "x + sin(1)^2 + cos(1)^2",
            "x + 1",
            "x",
            [("Subtract", "- x"), ("True for every value of $x$", "= 1")],
        ),
        ("(x+1)^1000000", "(x+1)^1000000", "x", []),  # never multiplied out
        ("1/x", "1/x", "x", []),  # not every value: x = 0 is none
    ],
)
def test_the_unknown_leaves_both_sides(
    lhs: str, rhs: str, variable: str, steps: list[tuple[str, str]]
) -> None:
    _, left, right = parse_equation(EquationInput(lhs=lhs, rhs=rhs, variables=[variable]))
    written = equation_key_steps(left, right, variable)
    assert len(written) == len(steps)
    for step, (label, formula) in zip(written, steps, strict=True):
        assert step.label.startswith(label)
        assert formula in step.formula


def test_a_value_the_equation_leaves_out_is_not_called_true() -> None:
    """x/x + x = x + 1 is no equation at 0, which its card leaves out."""
    intent = extract_math_intent("Solve x/x + x = x + 1")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and r"x \ne 0" in (block.canonical_answer or "")
    assert block.key_steps[-1].label == "True wherever both sides are defined"
    # What the model reads says the same.
    assert "True wherever both sides are defined" in block.text
    assert "every value" not in block.text and "all values" not in block.text


@pytest.mark.parametrize(
    "equation",
    [
        # True for some values only: neither "no solution" nor "all real numbers".
        "sqrt(x^2) = x",
        "ln(e^x) = x",
        "log(x^2) = 2log(x)",
        "log(x) = log(x)",
        "sqrt(x+1) = sqrt(x+1)",
        "(sqrt(x))^2 = x",
        "e^(ln(x)) = x",
    ],
)
@pytest.mark.parametrize("ask", ["", "Solve "])
def test_a_verdict_nothing_proves_is_not_given(ask: str, equation: str) -> None:
    """Late review of #3257, 2026-12-26."""
    intent = extract_math_intent(ask + equation)
    block = intent and _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert not block or "no solution" not in (block.canonical_answer or "")
    assert not block or "all real numbers" not in (block.canonical_answer or "")


@pytest.mark.parametrize(
    "equation",
    ["sqrt(x) = -1", "2^x = 0", "1/x = 0", "x^2/x = 0", "|x| = -2", "x + 1 = x", "sin(x) = 2"],
)
def test_a_contradiction_keeps_its_verdict(equation: str) -> None:
    intent = extract_math_intent(f"Solve {equation}")
    assert intent is not None
    block = _build_verified_block(intent, Settings(math_tools_enabled=True))
    assert block is not None and "no" in (block.canonical_answer or "")
