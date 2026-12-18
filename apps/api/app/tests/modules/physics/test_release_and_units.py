"""A fall at g has one release reader; a protective device's rating is no given; a formal
reading answers in the asked unit."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.physics import formal_read
from app.modules.physics.device_ratings import without_device_ratings
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.release import is_vertical_release
from app.modules.physics.scene_drawing.guards import GUARDS
from app.modules.physics.scene_drawing.values import Stated
from app.modules.physics.solver import solve_physics
from app.services.formal.answer import FormalAnswer, FormalValue


def _answer(text: str) -> str | None:
    from app.modules.physics.display import plain_quantity

    intent = extract_physics_intent(text)
    if intent is None:
        return None
    quantity = solve_physics(intent).quantities[0]
    return plain_quantity(quantity.value, quantity.unit)


@pytest.mark.parametrize(
    "text",
    [
        # Held up as it falls: no free fall (a checked 44.1 m before).
        "A skydiver with a parachute is dropped from a helicopter. How far does she fall in 3 s?",
        "Using g = 10 m/s^2, how far does a skydiver with a parachute fall from rest in 3 s?",
        # Carried as it leaves, with no speed read for the carrier: a launch, not a drop.
        "A sandbag is dropped from a balloon rising at 5 m/s. How far does it fall in 3 s?",
        "A package is dropped from a plane flying horizontally at a height of 500 m. How long "
        "does it take to reach the ground?",
        # Drag not set aside, brought in or stated.
        "A ball falls from rest with air resistance. How far does it fall in 2 s?",
        "A ball falls from rest and drag acts on it. How far does it fall in 2 s?",
    ],
)
def test_a_disturbed_fall_declines(text: str) -> None:
    assert _answer(text) is None
    assert GUARDS["free_fall"](Stated.of(text), {})


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # The carrier's speed read as the launch: answered at it.
        (
            "A balloon rising at 5 m/s drops a sandbag from 100 m. How long does it take to "
            "reach the ground?",
            "5.05 s",
        ),
        (
            "A package is dropped from a plane flying horizontally at 200 m/s at a height of "
            "500 m. How long does it take to reach the ground?",
            "10.10 s",
        ),
        # Drag set aside: the fall before the parachute opens is free.
        (
            "A skydiver jumps from a plane and falls for 3 s before opening her parachute. How "
            "far does she fall? Ignore air resistance.",
            "44.15 m",
        ),
        # Leaving the top of a hill is no motion along it.
        (
            "A stone is dropped from the top of a 45 m hill. How long does it take to fall?",
            "3.03 s",
        ),
        ("A ball is dropped from a 20 m tower. How long does it take to land?", "2.02 s"),
        # Its world's own g is no other acceleration.
        (
            "On planet X, a dropped rock accelerates at 4.0 m/s². How long does it take to "
            "fall 10 m?",
            "2.24 s",
        ),
        # Drag named only in a question about it leaves the fall free.
        (
            "A ball is dropped from a 20 m tower. How long does it take to land, and why can "
            "air resistance be ignored?",
            "2.02 s",
        ),
    ],
)
def test_a_plain_or_read_launch_is_answered(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    ("text", "drawn"),
    [
        ("A ball released from rest falls for 3 s.", True),
        ("A ball falls from rest for 3 s.", True),
        ("A sandbag is dropped from a rising balloon.", False),
        ("A ball falls from rest with an acceleration of 5 m/s^2.", False),
    ],
)
def test_the_drawn_drop_reads_the_same_release(text: str, drawn: bool) -> None:
    assert is_vertical_release(text) is drawn


_COIL = "A 2 H inductor carries 2 A{}. The current is switched off in 0.1 s. What emf is induced?"


@pytest.mark.parametrize(
    "text",
    [
        _COIL.format(" that goes through it to a 5 A fuse"),
        _COIL.format(", which goes through a fuse rated to 5 A"),
        _COIL.format(". Its fuse's rating is 5 A"),
    ],
)
def test_a_fuse_rating_is_no_given_however_it_is_said(text: str) -> None:
    assert _answer(text) == "40 V"


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (
            "A 2 kW kettle on a 230 V supply is fused at 13 A. What current does the kettle draw?",
            "8.70 A",
        ),
        (
            "A heater draws 4 A from a 230 V mains circuit with a 30 A circuit breaker. What is its "
            "power?",
            "920 W",
        ),
    ],
)
def test_a_device_rating_beside_another_law_is_set_aside(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    "text",
    [
        "A 2 kW kettle on 230 V. Will a 5 A fuse blow?",
        "Which fuse, 3 A or 13 A, should be fitted?",
        "A kettle draws 8.7 A. Is a 13 A fuse suitable?",
        "Choose a suitable fuse from 3 A, 5 A and 13 A.",
    ],
)
def test_a_question_about_the_device_keeps_its_rating(text: str) -> None:
    assert without_device_ratings(text) == text


async def test_a_formal_reading_answers_in_the_asked_unit(monkeypatch: pytest.MonkeyPatch) -> None:
    """A setup written in SI answers a question asked "in km/h" in km/h, as a solver's card."""
    value = FormalValue(part="", symbol="v", value=30.0, unit="m/s", low=29.0, high=31.0, uses=())

    async def reading(*_: Any, **__: Any) -> Any:
        return SimpleNamespace(result=None)

    monkeypatch.setattr(formal_read, "formal_reading", reading)
    monkeypatch.setattr(formal_read, "answer_of", lambda _: FormalAnswer(values=(value,)))
    answer = await formal_read.formal_answer(
        "A cyclist covers 600 m in 20 s. What is her speed in km/h?",
        Settings(_env_file=None),  # type: ignore[call-arg]
    )
    assert answer is not None
    (shown,) = answer.values
    assert shown.unit == "km/h"
    assert shown.value == pytest.approx(108)
    assert (shown.low, shown.high) == (pytest.approx(104.4), pytest.approx(111.6))
