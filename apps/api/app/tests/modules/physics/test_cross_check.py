"""A verified physics answer held to the formal reader's reading (``physics.cross_check``).

The live QA round of 2026-11-22 found three checked wrong answers in 100 casual rewordings:
the extractors bound "slowing down at 3 m/s^2" as +3 and read "kicked sideways off a 30 m
cliff" as a fall in one line. Each is held here to the reading a model writes of it, as the
turn holds it, and two readings that differ leave the question to the model, unchecked.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.physics import cross_check as cc
from app.modules.physics.prompt import solve_or_say_why, unverified_physics_note
from app.services.formal.problem import FormalProblem
from app.services.formal.reader import FormalReading
from app.services.solving import VerifiedPhysicsBlock

_SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]

BRAKING = (
    "a car is slowing down at 3 m/s^2 for 4 s and at the end it is going 8 m/s. How fast was "
    "it going before it started braking?"
)
KICKED = (
    "a ball gets kicked sideways at 15 m/s off a 30 m cliff, whats its vertical velocity after 2 s?"
)
THROWN = "a ball gets thrown sideways at 10 m/s off a 20 m high cliff. whats its speed after 1 s?"
SPEED_UP = "A car speeds up from 10 m/s to 30 m/s in 4 s. How far does it go?"


def _ask(value: float | None, unit: str, *, symbol: str = "x", part: str = "") -> dict[str, Any]:
    return {"part": part, "symbol": symbol, "unit": unit, "answer": value}


def _setup(*asked: dict[str, Any]) -> FormalProblem:
    return FormalProblem.model_validate({"equations": ["x = 1"], "asked": list(asked)})


def _server(
    value: float, unit: str, *, symbol: str = "x", part: str = "", band: float = 0.0
) -> dict[str, Any]:
    return {
        "part": part,
        "symbol": symbol,
        "value": value,
        "unit": unit,
        "low": value * (1 - band),
        "high": value * (1 + band),
        "agrees": True,
    }


def _asks(setup: FormalProblem, *server: dict[str, Any]) -> list[cc.ReadAsk]:
    """The reading of ``setup``; with no server values given, the server solved each ask to
    the setup's own answer (a case about units, signs and kinds, not about who solved it)."""
    if not server:
        server = tuple(
            _server(asked.answer, asked.unit, symbol=asked.symbol, part=asked.part)
            for asked in setup.asked
            if asked.answer is not None
        )
    return cc.reading_asks(setup, {"solved": bool(server), "answers": list(server)})


@pytest.mark.parametrize(
    ("answers", "asks", "found"),
    [
        # The QA round's three: the solver's reading against the model's.
        ([(-4.0, "m/s")], _asks(_setup(_ask(20, "m/s")), _server(20, "m/s")), "disagree"),
        ([(15.0, "m/s")], _asks(_setup(_ask(-19.6, "m/s")), _server(-19.62, "m/s")), "disagree"),
        ([(30.0, "m/s")], _asks(_setup(_ask(14.0, "m/s")), _server(14.01, "m/s")), "disagree"),
        # The same value in another unit of its kind, and a sign that is only a direction.
        ([(20.0, "m/s")], _asks(_setup(_ask(72, "km/h"))), "agree"),
        ([(6.0, "m/s²")], _asks(_setup(_ask(6, "m/s^2"))), "agree"),
        ([(6.0, "m/s^2")], _asks(_setup(_ask(6, "m/s²"))), "agree"),
        ([(1.0, "cm²")], _asks(_setup(_ask(1, "cm³"))), "disagree"),
        ([(36750.0, "J")], _asks(_setup(_ask(-36750, "J"))), "disagree"),
        ([(36750.0, "J")], _asks(_setup(_ask(36750, "J")), _server(-36750, "J")), "disagree"),
        ([(-6.0, "m/s²")], _asks(_setup(_ask(6, "m/s²"))), "disagree"),
        ([(-5.0, "degC")], _asks(_setup(_ask(5, "degC"))), "disagree"),
        ([(-19.62, "m/s")], _asks(_setup(_ask(19.62, "m/s"))), "agree"),
        # Within the band the standard constants allow (g as 9.8 or 10), or 2%.
        ([(2.02, "s")], _asks(_setup(_ask(None, "s")), _server(2.0, "s", band=0.02)), "agree"),
        ([(0.759, "eV")], _asks(_setup(_ask(0.77, "eV"))), "agree"),
        ([(0.759, "eV")], _asks(_setup(_ask(0.80, "eV"))), "disagree"),
        # Either the server's value or the setup's own answer may be the one it agrees with.
        ([(80.0, "m")], _asks(_setup(_ask(85, "m")), _server(80, "m")), "agree"),
        ([(80.0, "m")], _asks(_setup(_ask(80, "m")), _server(85, "m")), "agree"),
        # A card may show more than was asked (both balls' speeds after the collision)...
        ([(2.0, "m/s"), (4.0, "m/s")], _asks(_setup(_ask(4, "m/s"))), "agree"),
        ([(1.96, "m/s^2"), (7.85, "N")], _asks(_setup(_ask(7.84, "N"))), "agree"),
        # ...and a partial solve less than the reading asks.
        (
            [(3.0, "s")],
            _asks(_setup(_ask(3, "s", symbol="t"), _ask(44.1, "m", symbol="d"))),
            "agree",
        ),
        ([(3.0, "s")], _asks(_setup(_ask(3, "s", part="a"), _ask(5, "s", part="b"))), "agree"),
        # The reading asks another quantity: it read another question.
        ([(20.0, "J")], _asks(_setup(_ask(4, "s"))), "disagree"),
        # A temperature change in kelvin is the same change in °C; an absolute one still reads.
        ([(10.0, "K")], _asks(_setup(_ask(10, "degC"))), "agree"),
        ([(318.15, "K")], _asks(_setup(_ask(45, "degC"))), "agree"),
        ([(12.0, "K")], _asks(_setup(_ask(10, "degC"))), "disagree"),
        # An angle is no ratio, though pint reads both as plain numbers.
        ([(30.0, "°")], _asks(_setup(_ask(1.5, ""))), "disagree"),
        ([(30.0, "°")], _asks(_setup(_ask(0.5236, "rad"))), "agree"),
        # Nothing to hold it to: no value asked, or units neither side reads.
        ([(20.0, "J")], [], "unread"),
        ([(20.0, "J")], _asks(_setup(_ask(None, "J"))), "unread"),
        ([(20.0, "zorks")], _asks(_setup(_ask(20, "J"))), "unread"),
        ([], _asks(_setup(_ask(20, "J"))), "unread"),
    ],
)
def test_verdict_holds_the_solver_to_the_reading(
    answers: list[tuple[float, str]], asks: list[cc.ReadAsk], found: str
) -> None:
    assert cc.verdict(answers, asks) == found


# The owner's cliff throw (2026-11-23): the solver's 4.82 s and 98.81 m are right.
CLIFF_ANSWERS = [(4.82488, "s"), (98.8078, "m")]


@pytest.mark.parametrize(
    "result",
    [
        {"solved": False, "answers": [], "error": "no setup"},
        {"solved": False, "answers": [], "error": "no real solution"},
    ],
)
def test_a_reading_the_server_could_not_solve_never_drops_a_check(result: dict[str, Any]) -> None:
    # The reading model's own arithmetic (4.22 s, 86.4 m) is no reading to hold it to.
    setup = _setup(_ask(4.22, "s", symbol="t"), _ask(86.4, "m", symbol="d"))
    assert cc.reading_asks(setup, result) == []
    assert cc.verdict(CLIFF_ANSWERS, cc.reading_asks(setup, result)) == "unread"


def test_an_ask_the_server_left_unsolved_is_left_out() -> None:
    # The server solved the time (4.828 s, g as 9.8 to 9.81) but not the distance; the model's
    # 86.4 m alone holds nothing, and the time agrees.
    setup = _setup(_ask(4.22, "s", symbol="t"), _ask(86.4, "m", symbol="d"))
    asks = cc.reading_asks(setup, {"solved": True, "answers": [_server(4.828, "s", symbol="t")]})
    assert [ask.unit for ask in asks] == ["s"]
    assert cc.verdict(CLIFF_ANSWERS, asks) == "agree"


def test_a_partial_solve_never_drops_the_kind_it_left_unsolved() -> None:
    # The server solved the distance but not the time; the card shows only the time.
    setup = _setup(_ask(4.22, "s", symbol="t"), _ask(98.8, "m", symbol="d"))
    result = {"solved": True, "answers": [_server(98.8, "m", symbol="d")]}
    asks = cc.reading_asks(setup, result)
    unsolved = cc.unsolved_units(setup, result)
    assert unsolved == ["s"]
    assert cc.verdict([(4.82488, "s")], asks, unsolved=unsolved) == "unread"
    # A reading that asked only another kind still read another question.
    assert cc.verdict([(20.0, "J")], asks, unsolved=unsolved) == "disagree"


async def test_an_unsolved_reading_leaves_the_check_standing() -> None:
    block = _block(SPEED_UP)
    reading = FormalReading(_setup(_ask(60, "m")), {"solved": False, "answers": []})
    with patch("app.modules.physics.formal_read.formal_reading", AsyncMock(return_value=reading)):
        assert await cc.cross_check(block, SPEED_UP, _SETTINGS) == "unread"


def _block(question: str) -> VerifiedPhysicsBlock:
    outcome, block, _why = solve_or_say_why(question, _SETTINGS, None)
    assert outcome == "verified" and isinstance(block, VerifiedPhysicsBlock), outcome
    return block


def test_the_solver_answers_carry_their_units() -> None:
    assert cc.solver_answers(_block(SPEED_UP)) == [(80.0, "m")]


def _reading(*asked: dict[str, Any], server: tuple[dict[str, Any], ...] = ()) -> FormalReading:
    return FormalReading(_setup(*asked), {"solved": bool(server), "answers": list(server)})


async def test_a_reading_that_differs_is_a_disagreement() -> None:
    block = _block(SPEED_UP)
    reading = _reading(_ask(60, "m"), server=(_server(60, "m"),))
    with patch("app.modules.physics.formal_read.formal_reading", AsyncMock(return_value=reading)):
        assert await cc.cross_check(block, SPEED_UP, _SETTINGS) == "disagree"


async def test_a_reading_that_agrees_keeps_the_check() -> None:
    block = _block(SPEED_UP)
    reading = _reading(_ask(80, "m"), server=(_server(80, "m"),))
    with patch("app.modules.physics.formal_read.formal_reading", AsyncMock(return_value=reading)):
        assert await cc.cross_check(block, SPEED_UP, _SETTINGS) == "agree"


@pytest.mark.parametrize("failure", ["none", "raises", "late"])
async def test_no_reading_in_time_leaves_the_check_standing(failure: str) -> None:
    block = _block(SPEED_UP)

    async def read(*_args: Any, **_kwargs: Any) -> FormalReading | None:
        if failure == "raises":
            raise RuntimeError("provider down")
        if failure == "late":
            await asyncio.sleep(5)
        return None

    settings = _SETTINGS.model_copy(update={"cross_check_wait_seconds": 0.05})
    with patch("app.modules.physics.formal_read.formal_reading", read):
        assert await cc.cross_check(block, SPEED_UP, settings) == "unread"


_FIRST, _SECOND = "smart-chat", "free-chat"


@pytest.mark.parametrize(
    ("first", "second", "found", "second_asked"),
    [
        # The first reading decides when the server solved it; no second read.
        ("agree", "disagree", "agree", False),
        ("disagree", "agree", "disagree", False),
        # Unsolved, its own arithmetic agreeing: nothing to doubt, the check stands unread.
        ("unsolved-agree", "disagree", "unread", False),
        # Unsolved, its own arithmetic against it: a doubt, so the second reader is asked,
        # and only a solved second reading decides (the 175 m for 125 m solve is caught).
        ("unsolved-disagree", "disagree", "disagree", True),
        ("unsolved-disagree", "agree", "agree", True),
        ("unsolved-disagree", "unsolved-disagree", "unread", True),
        ("unsolved-disagree", "none", "unread", True),
        ("none", "disagree", "unread", False),
    ],
)
async def test_a_second_reader_only_on_a_doubt(
    first: str, second: str, found: str, second_asked: bool
) -> None:
    block = _block(SPEED_UP)  # the solver's 80 m is right
    kinds = {
        "agree": _reading(_ask(80, "m"), server=(_server(80, "m"),)),
        "disagree": _reading(_ask(60, "m"), server=(_server(60, "m"),)),
        "unsolved-agree": _reading(_ask(80, "m")),  # the reader's own 80 m, no server value
        "unsolved-disagree": _reading(_ask(60, "m")),  # the reader's own 60 m, no server value
        "none": None,
    }
    asked: list[str | None] = []

    async def read(_question: str, _settings: Any, *, model_alias: str | None = None) -> Any:
        asked.append(model_alias)
        return kinds[first if model_alias == _FIRST else second]

    with patch("app.modules.physics.formal_read.formal_reading", read):
        assert await cc.cross_check(block, SPEED_UP, _SETTINGS) == found
    assert asked == ([_FIRST, _SECOND] if second_asked else [_FIRST])


async def test_a_block_with_no_number_is_never_read() -> None:
    block = replace(_block(SPEED_UP), answer_values=(), answer_units=(), physics_parts=())
    reading = AsyncMock()
    with patch("app.modules.physics.formal_read.formal_reading", reading):
        assert await cc.cross_check(block, SPEED_UP, _SETTINGS) == "unread"
    reading.assert_not_called()


async def _solve(question: str, reading: FormalReading | None, settings: Settings) -> Any:
    from app.modules.physics.subject import PHYSICS_SUBJECT
    from app.services.subjects.registry import SubjectRequest

    request = SubjectRequest(text=question, math_text=question)
    with (
        patch("app.modules.physics.formal_read.formal_reading", AsyncMock(return_value=reading)),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        return await PHYSICS_SUBJECT.solve(request, settings)


async def _in_process(fn: Any, *args: Any, **_kwargs: Any) -> Any:
    return fn(*args)


async def test_the_turn_leaves_a_contradicted_answer_to_the_model() -> None:
    """A second reading that differs: no check, no solver value in the prompt, the model's
    own unverified answer (and no "could not be verified" claim)."""
    reading = _reading(_ask(60, "m"), server=(_server(60, "m"),))
    augmentation = await _solve(SPEED_UP, reading, _SETTINGS)
    assert augmentation.verified is None
    assert augmentation.prompt_block == unverified_physics_note()
    assert augmentation.unverified is False


async def test_disputed_motion_preserves_constraints_without_copying_an_answer() -> None:
    question = (
        "An object with initial velocity -12 m/s has constant acceleration +3 m/s². "
        "Find the velocity after a distance of 30 m."
    )
    reading = _reading(_ask(18, "m/s"), server=(_server(18, "m/s"),))
    augmentation = await _solve(question, reading, _SETTINGS)
    assert augmentation.verified is None
    assert "both legs" in augmentation.prompt_block
    assert "6 m/s" not in augmentation.prompt_block and "18 m/s" not in augmentation.prompt_block


async def test_the_turn_keeps_an_answer_the_reading_agrees_with() -> None:
    reading = _reading(_ask(80, "m"), server=(_server(80, "m"),))
    augmentation = await _solve(SPEED_UP, reading, _SETTINGS)
    assert isinstance(augmentation.verified, VerifiedPhysicsBlock)
    assert augmentation.verified.answer_values == (80.0,)


@pytest.mark.parametrize(
    "switch", ["physics_cross_check_enabled", "formal_reader_enabled"], ids=str
)
async def test_off_every_solver_answer_is_checked_as_before(switch: str) -> None:
    reading = _reading(_ask(60, "m"), server=(_server(60, "m"),))
    settings = _SETTINGS.model_copy(update={switch: False})
    augmentation = await _solve(SPEED_UP, reading, settings)
    assert isinstance(augmentation.verified, VerifiedPhysicsBlock)


# --- the QA round's three, read right or left to the model by the solver itself --------------


def test_slowing_down_at_a_rate_is_a_negative_acceleration() -> None:
    """Any tense of slowing or braking "at" a rate signs it: v_i = v_f - at = 8 + 12."""
    assert cc.solver_answers(_block(BRAKING)) == [(20.0, "m/s")]
    slowed = "a car slowed down at 2 m/s^2 for 3 s from 15 m/s. what is its final speed?"
    assert cc.solver_answers(_block(slowed)) == [(9.0, "m/s")]


@pytest.mark.parametrize("question", [KICKED, THROWN])
def test_a_sideways_launch_off_a_cliff_is_no_motion_along_one_line(question: str) -> None:
    """Its height is no displacement along its speed: the one-line laws decline it, and the
    formal reader and the model answer it (v_y = gt, |v| = sqrt(u² + (gt)²))."""
    outcome, block, _why = solve_or_say_why(question, _SETTINGS, None)
    assert block is None and outcome in ("note", "failed")


def test_a_sideways_launch_is_level_for_the_projectile_laws() -> None:
    """One word set for both: "sideways", like "horizontally", states the 0° launch."""
    question = "a ball gets kicked sideways at 15 m/s off a 30 m cliff. how far does it land?"
    ((value, unit),) = cc.solver_answers(_block(question))
    assert unit == "m" and value == pytest.approx(15 * (2 * 30 / 9.81) ** 0.5, rel=1e-3)


async def test_a_disputed_distance_keeps_the_turning_point() -> None:
    q = "A skateboard starts at -8 m/s with acceleration +2 m/s². How far in 7 s?"
    reading = _reading(_ask(-7, "m"), server=(_server(-7, "m"),))
    augmentation = await _solve(q, reading, _SETTINGS)
    assert augmentation.verified is None
    assert "adding the lengths" in augmentation.prompt_block
    assert "25 m" not in augmentation.prompt_block
