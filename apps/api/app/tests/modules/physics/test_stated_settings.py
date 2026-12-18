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
    # A unit nothing reads after the setting's own name is unread, never ignored.
    assert unread("specific heat of water 4.2 kJ/zorb", WATER_HEAT)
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


# Review of #3118: each wrong answer the first version checked now answers right or declines,
# and each question main answered keeps its answer.
@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # A setting is held only in the inputs a law fills it into: a car's 9.81 m/s² is the
        # car's, whatever g the question takes.
        (
            "Take g = 10. A car accelerates uniformly from rest at 9.81 m/s² for 2 s. How far "
            "does it travel?",
            19.62,
        ),
        # A stated density in g/cm³ is 1000 kg/m³, never 1.
        ("What is the pressure 10 m deep in water? The density of water is 1 g/cm^3.", 98100.0),
        ("What is the pressure 5 m deep in water? Density of water = 1.03 g/cm^3.", 50521.5),
        # A count after "gravity," is no g.
        (
            "Under gravity, 2 identical stones are dropped from a 45 m cliff. How long does each"
            " take to fall?",
            (2 * 45 / 9.81) ** 0.5,
        ),
        # A label's own statement after it is the value, never the speed written before it.
        (
            "A 700 Hz siren approaches a stationary observer at 30 m/s as the speed of sound is "
            "340 m/s. What frequency does the observer hear?",
            700 * 340 / 310,
        ),
        # A temperature or a place after the name is where the value holds, never the value.
        (
            "A tuning fork vibrates at 512 Hz. The speed of sound in air at 20 °C is 343 m/s. "
            "What is the wavelength of the sound?",
            343 / 512,
        ),
        (
            "A 500 Hz siren approaches a stationary observer at 20 m/s. The speed of sound in "
            "air at 20 °C is 343 m/s. What frequency does the observer hear?",
            500 * 343 / 323,
        ),
        (
            "A block of 0.002 m^3 is fully submerged in water. The density of water in the tank"
            " at 4 °C is 1000 kg/m^3. Find the buoyant force.",
            1000 * 0.002 * 9.81,
        ),
        (
            "A 600 Hz horn approaches a stationary listener at 15 m/s. The speed of sound on "
            "that day at 0 degrees Celsius is 331 m/s. What frequency is heard?",
            600 * 331 / 316,
        ),
        # "Sound travels 1700 m" is a distance, never a speed of sound.
        ("Sound travels 1700 m through the air at 340 m/s. How long does it take?", 5.0),
        # A specific heat in kJ is read whole.
        (
            "How much heat is needed to warm 2 kg of water by 10 °C? Specific heat of water = "
            "4.2 kJ/kg°C",
            84000.0,
        ),
        (
            "How much heat is needed to warm 2 kg of water by 10 °C? Specific heat of water is "
            "4.2 kJ/kg K",
            84000.0,
        ),
        # A stated e is the particle's setting: an alpha particle carries two of them.
        (
            "An alpha particle is accelerated through a potential difference of 100 V. Find the"
            " energy gained. Take the elementary charge as 1.6e-19 C.",
            3.2e-17,
        ),
        (
            "An electron is accelerated through 200 V. How much energy does it gain? The "
            "elementary charge is 1.6e-19.",
            3.2e-17,
        ),
    ],
)
def test_a_stated_setting_is_read_only_where_it_is_stated(text: str, answer: float) -> None:
    intent = extract_physics_intent(text)
    assert intent is not None
    result = solve_physics(intent).quantities[0]
    from app.modules.physics.solvers.si import to_si

    assert to_si(result.value, result.unit) == pytest.approx(answer, rel=1e-4)


@pytest.mark.parametrize(
    "text",
    [
        # "2 m/s as the speed of sound is 340 m/s": the walker's speed, never the sound's.
        "A 700 Hz siren approaches you at 30 m/s while you walk toward it at 2 m/s as the speed"
        " of sound is 340 m/s. What frequency do you hear?",
        "A 600 Hz horn moves toward you at 20 m/s and you run at 3 m/s as the speed of sound "
        "is 330 m/s. What frequency do you hear?",
    ],
)
def test_a_value_before_a_label_is_never_the_setting_unless_set(text: str) -> None:
    intent = extract_physics_intent(text)
    params = None if intent is None else intent.physics_params
    assert params is None or params.get("v_sound") in {340.0, 330.0}
    assert params is None or not {2.0, 3.0} <= set(params.values()) - {params.get("v_sound")}


@pytest.mark.parametrize(
    ("setting", "text", "value"),
    [
        (SOUND_SPEED, "the speed of sound in air at 20 °C is 343 m/s", 343.0),
        (SOUND_SPEED, "the speed of sound at room temperature is 340", 340.0),
        (SOUND_SPEED, "sound travels at 330 m/s", 330.0),
        (SOUND_SPEED, "using 340 m/s as the speed of sound", 340.0),
        (SOUND_SPEED, "it moves at 2 m/s as the speed of sound is 340 m/s", 340.0),
        (WATER_DENSITY, "the density of water at 4 °C is 1000 kg/m^3", 1000.0),
        (WATER_DENSITY, "the density of water is 1 g/cm^3", 1000.0),
        (WATER_HEAT, "specific heat of water = 4.2 kJ/kg°C", 4200.0),
        (WATER_HEAT, "the specific heat capacity of water is 4.2 kJ/(kg K)", 4200.0),
        (GRAVITY, "g = 10, find the time", 10.0),
        (GRAVITY, "(10 N/kg for g)", 10.0),
    ],
)
def test_a_setting_is_read_in_its_statement_shapes(
    setting: object, text: str, value: float
) -> None:
    assert stated_value(text, setting) == pytest.approx(value)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("setting", "text"),
    [
        # A count after "gravity," a length after "sound travels", a value before a label
        # with no verb that sets it, a temperature where the value holds.
        (GRAVITY, "Under gravity, 2 identical stones are dropped"),
        (GRAVITY, "under gravity 3 balls fall"),
        (SOUND_SPEED, "Sound travels 1700 m through the air"),
        (SOUND_SPEED, "you walk at 2 m/s as the speed of sound"),
        (SOUND_SPEED, "the speed of sound in air at 20 °C"),
        (WATER_HEAT, "the specific heat of water in the kettle at 25 °C"),
        (WATER_DENSITY, "the density of water in the tank at 4 °C"),
        (GRAVITY, "the car accelerates at 9.81 m/s² for gravity reasons"),
        (SOUND_SPEED, "speed of sound 340 cars"),
        (GRAVITY, "gravity 5 times"),
    ],
)
def test_no_setting_is_read_outside_a_statement(setting: object, text: str) -> None:
    assert stated_value(text, setting) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "text",
    [
        # Readings that fill the electron's own mass over the one the question states, with no
        # unit for any other check to see: only the gate declines them.
        "An electron moves at 2e6 m/s. Find its de Broglie wavelength. Take the electron's mass"
        " as 9.1e-31.",
        "An electron moves at 2e6 m/s. Find its de Broglie wavelength. The electron's mass is "
        "9.1e-31.",
        "An electron moves at 2e6 m/s. Find its de Broglie wavelength (electron mass = 9.11e-31).",
        "What is the de Broglie wavelength of an electron travelling at 5e5 m/s? Use 9.1e-31 for"
        " the mass of an electron.",
        "An electron moves at 1e7 m/s. Calculate its de Broglie wavelength, taking the mass of "
        "the electron as 9.1e-31.",
    ],
)
def test_the_gate_declines_a_reading_that_kept_a_default(text: str) -> None:
    from unittest import mock

    from app.modules.physics import extract, stated_defaults

    def fresh() -> PhysicsIntent | None:
        extract._extract_physics_intent.cache_clear()
        extract.needs_physics.cache_clear()
        return extract_physics_intent(text)

    assert fresh() is None
    # The gate alone declines it: without it the electron's own mass is solved with.
    with mock.patch.object(stated_defaults, "fills_a_default", lambda *_args: False):
        held = fresh()
    fresh()
    assert held is not None and held.physics_params is not None
    assert held.physics_params["m"] == pytest.approx(9.1093837139e-31)


def _fresh(text: str) -> float | None:
    from app.modules.physics import extract

    extract._extract_physics_intent.cache_clear()
    extract.needs_physics.cache_clear()
    return _answer(text)


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # A ratio states no value of the setting: the default stands (review of #3118).
        (
            "A 700 Hz siren approaches you at 2 m/s. The speed of sound in water is 4.3 times "
            "greater than in air. What frequency do you hear?",
            700 * 343 / 341,
        ),
        (
            "How much heat raises 2 kg of water by 10 °C? The specific heat of water is 5 "
            "times that of sand.",
            83720.0,
        ),
        # Gravity's ratio leaves no g at all: declined, never 0.38 m/s².
        (
            "A stone is dropped from a 50 m cliff on Mars. The acceleration due to gravity on "
            "Mars is 0.38 times that on Earth. How long does it take to fall?",
            None,
        ),
        # The speed of sound a few words from its name, as the Doppler reader read it.
        (f"{_SIREN} Speed of sound ~ 330 m/s.", 700 * 330 / 300),
        (f"{_SIREN} The speed of sound is roughly 340 m/s.", 700 * 340 / 310),
        (f"{_SIREN} Let the speed of sound be 340 m/s.", 700 * 340 / 310),
        (f"{_SIREN} Take the speed of sound being 340 m/s.", 700 * 340 / 310),
        (f"{_SIREN} Speed of sound ≈ 340.", 700 * 340 / 310),
        # A density in g/cm³ is worked in kg/m³ by every fluid law.
        (
            "Oil of density 0.9 g/cm^3 flows through a pipe of cross-sectional area 0.02 m^2 "
            "at 3 m/s. Find the mass flow rate.",
            54.0,
        ),
        (
            "Use Bernoulli for water flow with initial height of 5 m and final height of 1 m. "
            "P1 is 100000 Pa, density 1 g/cm^3, v1 is 2 m/s and v2 is 2 m/s. Find P2.",
            139240.0,
        ),
    ],
)
def test_a_value_is_stated_only_where_its_statement_ends(text: str, answer: float | None) -> None:
    found = _fresh(text)
    if answer is None:
        assert found is None
    else:
        assert found == pytest.approx(answer, rel=1e-4)
