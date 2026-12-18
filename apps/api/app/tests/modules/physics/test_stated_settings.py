"""A value the question states for a setting beats the setting's default (``stated_constant``).

Physics round, 2026-12-17: "an ambulance siren at 700 Hz approaches you at 30 m/s. what
frequency do you hear? speed of sound 340" was solved with sound at 343 m/s and checked,
767.09 Hz for 767.74 Hz; "sound speed is 330" gave 530.96 Hz for 532.26 Hz. One reader reads
every setting a law fills on its own (g, the speed of sound, water's density and specific
heat, the atmosphere's pressure), by its name or symbol, with or without a unit; and one gate
(``fills_a_default``) declines any reading that still holds the default.
"""

from __future__ import annotations

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.extractors.stated_constant import (
    ATMOSPHERE,
    GRAVITY,
    SOUND_SPEED,
    WATER_DENSITY,
    WATER_HEAT,
    stated_value,
    unread,
    value_or_default,
)
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solver import solve_physics
from app.modules.physics.stated_defaults import fills_a_default

_SIREN = "A siren of 700 Hz approaches you at 30 m/s. What frequency do you hear?"


def _answer(text: str) -> float | None:
    intent = extract_physics_intent(text)
    if intent is None:
        return None
    return solve_physics(intent).quantities[0].value


@pytest.mark.parametrize(
    ("text", "sound"),
    [
        # The live turns.
        (
            "an ambulance siren at 700 Hz approaches you at 30 m/s. what frequency do you hear?"
            " speed of sound 340",
            340.0,
        ),
        (f"{_SIREN} sound speed is 330", 330.0),
        (f"{_SIREN} Speed of sound: 340.", 340.0),
        (f"{_SIREN} The speed of sound is 340 m/s.", 340.0),
        (f"{_SIREN} The speed of sound in air is 330 m/s.", 330.0),
        (f"{_SIREN} Take the speed of sound as 340.", 340.0),
        (f"{_SIREN} (Use 340 m/s for the speed of sound.)", 340.0),
        (f"{_SIREN} Sound travels at 335 m/s.", 335.0),
        (f"{_SIREN} The velocity of sound = 345 m/s.", 345.0),
        (f"{_SIREN} v_sound = 340", 340.0),
        (f"{_SIREN} The speed of sound is equal to 332 m/s.", 332.0),
        (f"{_SIREN} The sound's speed is 338.", 338.0),
    ],
)
def test_a_stated_speed_of_sound_is_the_one_solved_with(text: str, sound: float) -> None:
    intent = extract_physics_intent(text)
    assert intent is not None and intent.physics_params is not None
    assert intent.physics_params["v_sound"] == sound
    assert _answer(text) == pytest.approx(700 * sound / (sound - 30))


def test_no_stated_speed_of_sound_takes_the_default() -> None:
    assert _answer(_SIREN) == pytest.approx(700 * 343 / 313)


@pytest.mark.parametrize(
    "text",
    [
        f"{_SIREN} The speed of sound is 340 zorb/s.",
        f"{_SIREN} The speed of sound is 340 kg.",
    ],
)
def test_a_speed_of_sound_in_an_unread_or_other_unit_is_never_the_default(text: str) -> None:
    intent = extract_physics_intent(text)
    params = None if intent is None else intent.physics_params
    assert params is None or params.get("v_sound") != 343.0


@pytest.mark.parametrize(
    ("setting", "text", "value"),
    [
        (GRAVITY, "take g = 10", 10.0),
        (GRAVITY, "Take g as 9.8 m/s².", 9.8),
        (GRAVITY, "use 10 N/kg for g", 10.0),
        (GRAVITY, "the acceleration due to gravity on the Moon is 1.6 m/s^2", 1.6),
        (GRAVITY, "gravity is taken as 9.8", 9.8),
        (WATER_DENSITY, "density of water 998", 998.0),
        (WATER_DENSITY, "the density of pure water is 1.0 g/cm^3", 1000.0),
        (WATER_DENSITY, "water's density = 997 kg/m^3", 997.0),
        (WATER_DENSITY, "ρ_w = 1000 kg/m^3", 1000.0),
        (WATER_HEAT, "specific heat of water 4200", 4200.0),
        (WATER_HEAT, "Take the specific heat capacity of water as 4180 J/kg K.", 4180.0),
        (WATER_HEAT, "c_water = 4.2 kJ/(kg·K)", 4200.0),
        (WATER_HEAT, "water's specific heat is 4190", 4190.0),
        (ATMOSPHERE, "atmospheric pressure is 100 kPa", 100000.0),
        (ATMOSPHERE, "take atmospheric pressure as 1.0e5 Pa", 100000.0),
        (ATMOSPHERE, "P_atm = 101 kPa", 101000.0),
        (ATMOSPHERE, "the pressure of the atmosphere is 1 atm", 101325.0),
    ],
)
def test_each_setting_is_read_by_its_names(setting: object, text: str, value: float) -> None:
    assert stated_value(text, setting) == pytest.approx(value)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "text",
    [
        "the centre of gravity is 40 cm from the end",
        "a 500 g ball is lifted",
        "gravity of 5 kg",
        "a sound of 340 Hz",
    ],
)
def test_no_setting_is_read_from_another_quantity(text: str) -> None:
    assert all(
        stated_value(text, setting) is None
        for setting in (GRAVITY, SOUND_SPEED, WATER_DENSITY, WATER_HEAT, ATMOSPHERE)
    )


def test_a_setting_stated_in_a_unit_nothing_reads_has_no_default() -> None:
    assert unread("the speed of sound is 340 zorb/s", SOUND_SPEED)
    # A unit misread as another kind after the setting's own name is unread, never ignored.
    assert unread("specific heat of water 4.2 kJ/kg K", WATER_HEAT)
    # Gravity names other things too: "energy due to gravity of 5 kg" is a mass.
    assert not unread("the potential energy due to gravity of 5 kg", GRAVITY)
    assert value_or_default("the speed of sound is 340 zorb/s", SOUND_SPEED) is None
    assert value_or_default("a siren", SOUND_SPEED) == 343.0


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        (
            "How much heat is needed to warm 2 kg of water by 10 °C? specific heat of water 4200",
            84000.0,
        ),
        (
            "How much heat is needed to warm 2 kg of water by 10 °C? Take the specific heat "
            "capacity of water as 4180 J/kg K.",
            83600.0,
        ),
        (
            "A block of volume 0.002 m^3 is fully submerged in water. What is the buoyant force?"
            " density of water 998",
            998 * 0.002 * 9.81,
        ),
        (
            "What is the absolute pressure 50 m deep in seawater (density 1025 kg/m^3)? take "
            "atmospheric pressure as 1.0e5 Pa",
            1.0e5 + 1025 * 9.81 * 50,
        ),
        (
            "What is the energy of a photon of wavelength 500 nm? Planck's constant = 6.6e-34, "
            "speed of light = 3e8",
            6.6e-34 * 3e8 / 500e-9,
        ),
    ],
)
def test_a_law_solves_with_the_stated_value(text: str, answer: float) -> None:
    intent = extract_physics_intent(text)
    assert intent is not None
    result = solve_physics(intent).quantities[0]
    from app.modules.physics.solvers.si import to_si

    assert to_si(result.value, result.unit) == pytest.approx(answer, rel=1e-6)


def test_a_reading_that_holds_a_default_over_a_stated_value_is_declined() -> None:
    held = PhysicsIntent(
        kind="waves",
        physics_op="doppler_frequency",
        physics_params={"freq": 700.0, "v_src": 30.0, "v_sound": 343.0},
        physics_units={"freq": "Hz", "v_src": "m/s", "v_sound": "m/s"},
        operation="solve",
    )
    assert fills_a_default(held, f"{_SIREN} speed of sound 340")
    assert not fills_a_default(held, _SIREN)
    assert held.physics_params is not None
    own = held.model_copy(update={"physics_params": {**held.physics_params, "v_sound": 340.0}})
    assert not fills_a_default(own, f"{_SIREN} speed of sound 340")
