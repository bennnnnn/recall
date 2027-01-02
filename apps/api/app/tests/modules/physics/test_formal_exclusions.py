"""An equation can match the model's working and still use an excluded input."""

import time
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.physics import formal_read
from app.modules.physics.set_aside import states_excluded_part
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


@pytest.mark.parametrize(
    ("question", "quote", "named"),
    [
        ("A 5 kg block is pushed by 20 N. Friction is 2 N. Ignore friction.", "2 N", True),
        ("A 5 kg block feels a 2 N friction force. Ignore friction.", "2 N", True),
        ("The coefficient of friction between them is 0.3. Ignore friction.", "0.3", True),
        ("A cell has a 0.5 \u03a9 internal resistance. Ignore internal resistance.", "0.5", True),
        ("A cell, internal resistance: 2 ohm. Ignore internal resistance.", "2 ohm", True),
        ("Its internal resistance is 2 ohm. Ignore internal resistance.", "2  OHM", True),
        ("The internal resistance of a cell is 2 ohm. Ignore internal resistance.", "2 ohm", True),
        ("A 5 kg block feels 2 N of friction. Ignore friction.", "2 N", True),
        # Of the same kind as the part, and not the part: these readings are still a check.
        (
            "A 4 \u03a9 and a 6 \u03a9 resistor in parallel. Ignore internal resistance.",
            "4 \u03a9",
            False,
        ),
        ("Two identical 2 kg carts collide. Ignore friction.", "2 kg", False),
        ("Ignoring friction, a 20 N force pushes a 5 kg block.", "20 N", False),
        ("Ignore friction and find the speed after 3 s.", "3 s", False),
        ("Friction is 2 N on a 5 kg block.", "2 N", False),
    ],
)
def test_only_the_excluded_part_refuses_the_reading(question: str, quote: str, named: bool) -> None:
    assert states_excluded_part(question, quote) is named


def test_a_long_run_of_blanks_is_read_once() -> None:
    """8,000 blanks after a number took 7 s on the event loop."""
    text = "What is its acceleration? Ignore friction. 7" + " " * 30_000 + "end"
    started = time.perf_counter()
    assert not states_excluded_part(text, "7")
    assert time.perf_counter() - started < 1.0
