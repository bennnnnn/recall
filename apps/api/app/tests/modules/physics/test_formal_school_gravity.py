"""An Earth g the question does not state is the replies' 9.81 m/s² in the server's setup."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.physics import formal_read
from app.modules.physics.formal_read import _school_gravity
from app.services.formal.problem import FormalProblem


def _setup(value: str, *, constant: bool = True, quote: str = "") -> FormalProblem:
    return FormalProblem.model_validate(
        {
            "givens": [
                {"symbol": "m", "value": "60", "unit": "kg", "quote": "60 kg"},
                {"symbol": "h", "value": "20", "unit": "m", "quote": "20 m"},
                {
                    "symbol": "g",
                    "value": value,
                    "unit": "m/s^2",
                    "quote": quote,
                    "constant": constant,
                },
            ],
            "unknowns": [{"symbol": "E", "unit": "J"}],
            "equations": ["E = m*g*h"],
            "asked": [{"symbol": "E", "unit": "J", "answer": 11772}],
        }
    )


@pytest.mark.parametrize(
    ("question", "written", "taken"),
    [
        # The skier's setup wrote 9.8 against every reply's 9.81: its rebuild was refused and
        # a reply's 3600 J stood (live STEM check, 2026-12-18).
        ("A 60 kg skier descends 20 m. What is her potential energy loss?", "9.8", "9.81"),
        ("A 60 kg skier descends 20 m. What is her potential energy loss?", "10", "9.81"),
        # The question's own g, and another body's, stay as written.
        ("Take g = 10 m/s². A 60 kg skier descends 20 m. Her energy loss?", "10", "10"),
        ("On the Moon a 60 kg astronaut falls 20 m. His energy loss?", "1.62", "1.62"),
        # Another world's g in Earth's neighbourhood is its own (review of the change).
        ("A ball is dropped from 45 m on Venus. How long does it fall?", "8.87", "8.87"),
        ("A probe drops a rock 45 m on Saturn. How long does it fall?", "10.4", "10.4"),
        ("A ball is dropped from 45 m. How long does it fall?", "8.87", "8.87"),
    ],
)
def test_an_unstated_earth_g_is_the_replies_value(question: str, written: str, taken: str) -> None:
    assert _school_gravity(_setup(written), question).givens[2].value == taken


def test_a_quoted_value_is_no_constant_and_stays() -> None:
    setup = _setup("9.8", constant=False, quote="9.8 m/s²")
    assert _school_gravity(setup, "With 9.8 m/s² ... energy?").givens[2].value == "9.8"


@pytest.mark.asyncio
async def test_the_server_solves_the_setup_with_the_replies_g() -> None:
    """The wiring, not just the helper: the setup read with 9.8 is solved with 9.81."""
    solved = AsyncMock(return_value=None)
    with (
        patch.object(formal_read, "read_physics_setup", AsyncMock(return_value=_setup("9.8"))),
        patch.object(formal_read, "solved_reading", solved),
    ):
        await formal_read.formal_reading(
            "A 60 kg skier descends 20 m. What is her potential energy loss?", Settings()
        )
    assert solved.await_args is not None
    assert solved.await_args.args[0].givens[2].value == "9.81"
