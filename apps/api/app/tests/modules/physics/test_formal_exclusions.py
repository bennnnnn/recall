"""An equation can match the model's working and still use an excluded input."""

from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.physics import formal_read
from app.services.formal.problem import FormalProblem

_PUSH = "A 5 kg block is pushed by 20 N on a floor with μ = 0.2. What is its acceleration?"


def _push() -> FormalProblem:
    return FormalProblem.model_validate(
        {
            "givens": [
                {"symbol": "m", "value": "5", "unit": "kg", "quote": "5 kg"},
                {"symbol": "F", "value": "20", "unit": "N", "quote": "20 N"},
                {"symbol": "k", "value": "0.2", "quote": "0.2"},
                {"symbol": "g", "value": "9.81", "unit": "m/s^2", "constant": True},
            ],
            "unknowns": [{"symbol": "a", "unit": "m/s^2"}],
            "equations": ["a = F/m - k*g"],
            "asked": [{"symbol": "a", "unit": "m/s^2", "answer": 2.038}],
        }
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("instruction", "trusted"),
    [
        ("Neglecting air resistance and friction, ", False),
        ("Ignore friction. ", False),
        ("Ignore air resistance. ", True),
        ("Do not neglect friction. ", True),
        ("Ignore friction at the axle. ", True),
        ("", True),
    ],
)
async def test_the_equation_must_respect_the_question(
    instruction: str, trusted: bool, thread_sympy_executor: None
) -> None:
    read = AsyncMock(return_value=_push())
    with patch.object(formal_read, "read_physics_setup", read):
        answer = await formal_read.formal_answer(instruction + _PUSH, Settings())
    assert bool(answer and answer.solved and not answer.doubts) == trusted


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("part", "unit"),
    [("internal resistance", "ohm"), ("drag", "kg/m"), ("air resistance", "kg/s")],
)
async def test_a_symbol_cannot_hide_a_set_aside_input(part: str, unit: str) -> None:
    problem = FormalProblem.model_validate(
        {"givens": [{"symbol": "x", "value": "2", "unit": unit, "quote": f"2 {unit}"}]}
    )
    with (
        patch.object(formal_read, "read_physics_setup", AsyncMock(return_value=problem)),
        patch.object(formal_read, "solved_reading", AsyncMock(return_value=None)) as solve,
    ):
        await formal_read.formal_reading(f"The {part} is 2 {unit}. Ignore {part}.", Settings())
    solve.assert_not_awaited()
