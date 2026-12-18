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


# Review of #3114.
@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Nothing falls: a car at 9.8 m/s² on a level track.
        (
            "A car accelerates from rest at 9.8 m/s^2 along a horizontal track for 3 s. How far "
            "does it go?",
            "44.10 m",
        ),
        # A skydiver's energy at a height is mgh, parachute or not.
        (
            "A skydiver of mass 70 kg is in a plane 3000 m above the ground. What is her "
            "gravitational potential energy?",
            "2060100 J",
        ),
        # A slope the body only stands on is no path.
        (
            "A ball is dropped from a cliff on the hillside 30 m above the sea. How long does it "
            "take to fall?",
            "2.47 s",
        ),
        # Drag asked about, or set aside by "drag-free", acts on nothing.
        (
            "A ball is dropped from a 20 m tower. How long does it take to land? Explain the "
            "effect of air resistance.",
            "2.02 s",
        ),
        (
            "A ball is dropped from a 20 m tower. Assume drag-free motion. How long does it take "
            "to land?",
            "2.02 s",
        ),
    ],
)
def test_what_does_not_disturb_a_fall_is_answered(text: str, answer: str) -> None:
    assert _answer(text) == answer


def test_a_parachutes_fall_speed_still_declines() -> None:
    assert _answer("A skydiver with a parachute falls 100 m from rest. How fast is she?") is None


def test_the_drawn_drop_takes_the_g_its_reading_took() -> None:
    text = (
        "A ball is dropped from a 20 m tower; it accelerates at 10 m/s^2. How long does it take "
        "to land?"
    )
    assert is_vertical_release(text, (10.0,))


@pytest.mark.parametrize(
    "text",
    [
        "A 2 H inductor carries 2 A through fuse F1. The current is switched off in 0.1 s.",
        "A motor draws 10 A via fuses at 230 V. What power does it use?",
    ],
)
def test_a_current_through_a_fuse_is_no_rating(text: str) -> None:
    assert without_device_ratings(text) == text


@pytest.mark.parametrize(
    "text",
    [
        "A 13 A fuse protects a ring main at 230 V. What is the maximum power that can be drawn?",
        "A kettle is on a 230 V supply with a 13 A fuse. Calculate the maximum power it can "
        "safely draw.",
        "Is a 13 A fuse suitable for a 2.2 kW kettle on 230 V?",
    ],
)
def test_a_limit_the_device_sets_keeps_its_rating(text: str) -> None:
    assert without_device_ratings(text) == text


def test_a_one_sentence_question_beside_a_fuse_sets_its_rating_aside() -> None:
    text = "A 2 H inductor carries 2 A through a 5 A fuse; what emf if it stops in 0.1 s?"
    assert "5 A" not in without_device_ratings(text)


def _values(question: str, *values: FormalValue) -> list[tuple[str, float, str]]:
    answer = formal_read._in_the_asked_unit(FormalAnswer(values=values), question)
    return [(value.part, round(value.value, 4), value.unit) for value in answer.values]


def _value(part: str, number: float, unit: str) -> FormalValue:
    return FormalValue(
        part=part, symbol="x", value=number, unit=unit, low=number, high=number, uses=()
    )


def test_a_temperature_change_stays_a_change() -> None:
    question = (
        "4200 J of heat is given to 2 kg of water (c = 4200 J/kg°C). By how much does its "
        "temperature rise, in °C?"
    )
    assert _values(question, _value("", 0.5, "delta_degC")) == [("", 0.5, "°C")]
    assert _values("It is at 300 K. Its temperature in °C?", _value("", 300, "K")) == [
        ("", 26.85, "°C")
    ]


def test_a_percentage_stays_the_number_it_is() -> None:
    question = "A motor gives 90 J out of 100 J. What is its efficiency in percent?"
    assert _values(question, _value("", 90, "%")) == [("", 90.0, "percent")]


def test_each_part_is_in_its_own_asked_unit() -> None:
    question = "(a) Find the initial speed in m/s. (b) Find the final speed in km/h."
    assert _values(question, _value("a", 10, "m/s"), _value("b", 20, "m/s")) == [
        ("a", 10.0, "m/s"),
        ("b", 72.0, "km/h"),
    ]


# Review of #3114, round 2.
@pytest.mark.parametrize(
    ("text", "right"),
    [
        # A current that flows to or through a fuse is no rating, however the verb puts it.
        (
            "A 12 V battery drives 2 A through a lamp and 3 A passes fuse F1 to a heater. What "
            "is the total power?",
            "60 W",
        ),
        ("A current of 4 A passes fuse F1 for 10 s. What charge flows?", "40 C"),
    ],
)
def test_a_flowing_current_is_never_set_aside(text: str, right: str) -> None:
    assert without_device_ratings(text) == text
    assert _answer(text) in {None, right}


def test_only_a_fuse_kind_stands_between_a_rating_and_its_fuse() -> None:
    text = "A 2 H inductor carries 2 A through a 5 A cartridge fuse. What emf if it stops in 0.1 s?"
    assert "5 A" not in without_device_ratings(text)


@pytest.mark.parametrize(
    "ask",
    [
        "What power can the appliance draw?",
        "What is the highest power appliance it can supply?",
        "What power can it deliver before it cuts out?",
        "What power is dissipated in it at its rated current?",
    ],
)
def test_a_limit_asked_in_other_words_keeps_its_rating(ask: str) -> None:
    text = f"A kettle has a 13 A fuse and runs on 230 V. {ask}"
    assert without_device_ratings(text) == text


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # A throw or a roll off a table is a launch the reading takes, never a carrier's.
        (
            "A stone is thrown horizontally from a 45 m cliff. How long does it take to reach "
            "the ground?",
            "3.03 s",
        ),
        (
            "A ball rolls off a horizontal table 1.25 m high and lands 2 m from the table. What "
            "was its speed as it left the table?",
            "3.96 m/s",
        ),
    ],
)
def test_a_horizontal_launch_with_no_carrier_is_answered(text: str, answer: str) -> None:
    assert _answer(text) == answer


@pytest.mark.parametrize(
    "text",
    [
        # Drag the question sets, by a condition or by saying it acts, however it ends.
        "A ball is dropped from a 20 m tower and drag acts on it; how long does it take to land?",
        "A ball is dropped from a 20 m tower. How long does it take to land if air resistance "
        "acts?",
        "A ball is dropped from a 20 m tower. How long does it take to land, taking air "
        "resistance into account?",
        # The "free" of "free falls" sets nothing aside.
        "A ball subject to air resistance free falls from rest for 2 s. How far does it fall?",
    ],
)
def test_drag_the_question_sets_disturbs_the_fall(text: str) -> None:
    assert _answer(text) is None
    assert GUARDS["free_fall"](Stated.of(text), {})


def test_the_drawn_drop_takes_a_held_g() -> None:
    from app.services.law_binding.givens import Given

    text = "A ball is dropped from a 20 m tower; it accelerates at 10 m/s^2. How long to land?"
    held = {"g": Given(0, 0, 10.0, "m/s^2", "[length]^1 * [time]^-2", 10.0)}
    assert not GUARDS["free_fall"](Stated.of(text), held)
    assert GUARDS["free_fall"](Stated.of(text), {})


def test_a_temperature_change_in_kelvin_stays_a_change() -> None:
    question = "Water warms from 20 °C to 25 °C. What is the change in temperature in °C?"
    assert _values(question, _value("", 5, "K")) == [("", 5.0, "°C")]


@pytest.mark.parametrize(
    ("question", "written"),
    [
        # A spelling the unit registry does not read keeps the setup's own unit.
        ("Gas is at 300 K. What is its temperature in degrees Celsius?", ("", 300.0, "K")),
        # Hz and rpm count a turn differently: 20 Hz is 1200 rpm, never 190.99.
        ("A wheel turns 20 times per second. What is its rotation rate in rpm?", ("", 20, "Hz")),
    ],
)
def test_a_value_that_cannot_be_converted_surely_stays_as_written(
    question: str, written: tuple[str, float, str]
) -> None:
    assert _values(question, _value(*written)) == [written]


def test_a_part_the_question_numbers_otherwise_is_not_converted() -> None:
    question = "1. Find the initial speed in m/s. 2. Find the final speed in km/h."
    assert _values(question, _value("a", 10, "m/s"), _value("b", 20, "m/s")) == [
        ("a", 10.0, "m/s"),
        ("b", 20.0, "m/s"),
    ]
