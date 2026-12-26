"""An equation true for every value, or for none, gets its working and not only a verdict."""

import pytest

from app.modules.math.schemas import EquationInput
from app.modules.math.solve.key_steps import equation_key_steps
from app.modules.math.solve.parse import parse_equation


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
