"""The graphs of a law the physics round of 2026-12-17 asked for and did not get: an
oscillation against time (T8 #12) and a heating curve (T13 #11), each worked out by the server
from the question's own values, and nothing drawn when a value has no place on it."""

from __future__ import annotations

import json
import math
from typing import Any

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.scene_drawing.values import Stated

_SHM = "draw the displacement-time graph for SHM with amplitude 5 cm and frequency 2 Hz"
_ICE = "100 g of ice at -10 C is heated to water at 20 C. total heat? c_ice 2100, L 334000, c_water 4200"
_STEAM = (
    "How much heat turns 2 kg of ice at −20 °C into steam at 110 °C? c ice 2100 J/kg K, "
    "Lf 3.34e5 J/kg, c water 4200 J/kg°C, Lv 2.26 MJ/kg, c steam 2010 J/(kg K)"
)


def _graph(block: dict[str, Any], question: str, earlier: list[str] | None = None) -> Any:
    fences = problem_fences([json.dumps(block)], question, earlier or [], True)
    if not fences:
        return None
    assert len(fences) == 1 and fences[0].startswith("```graph\n")
    return json.loads(fences[0].removeprefix("```graph\n").removesuffix("\n```").strip("`\n"))


def _shm(**values: str) -> dict[str, Any]:
    return {"kind": "relation", "law": "shm", "values": values, "x": "time"}


def _heating(**values: str) -> dict[str, Any]:
    return {"kind": "relation", "law": "heating", "values": values, "x": "heat"}


def test_shm_displacement_starts_at_the_middle_over_two_periods() -> None:
    graph = _graph(_shm(amplitude="5 cm", frequency="2 Hz"), _SHM)
    assert graph["title"] == "x–t" and graph["y_label"] == "x (cm)"
    points = {round(t, 6): x for t, x in graph["points"]}
    assert points[0.0] == 0.0 and graph["x_max"] == 1.0  # two periods of 0.5 s
    assert math.isclose(points[0.125], 5.0, abs_tol=1e-6)  # A at a quarter period
    assert math.isclose(points[0.375], -5.0, abs_tol=1e-6)
    assert all(x >= -5.0 - 1e-9 and x <= 5.0 + 1e-9 for _, x in graph["points"])


def test_shm_released_from_an_end_starts_at_the_amplitude() -> None:
    question = "a mass on a spring is pulled 3 cm from equilibrium and released. period 0.4 s. draw its x-t graph"
    graph = _graph(_shm(amplitude="3 cm", period="0.4 s"), question)
    assert graph["points"][0] == [0.0, 3.0]


def test_shm_velocity_and_acceleration() -> None:
    velocity = _graph({**_shm(amplitude="5 cm", frequency="2 Hz"), "y": "velocity"}, _SHM)
    assert velocity["y_label"] == "v (cm/s)"
    assert math.isclose(velocity["points"][0][1], 5 * 2 * math.pi * 2, rel_tol=1e-6)  # Aω
    acceleration = _graph({**_shm(amplitude="5 cm", frequency="2 Hz"), "y": "acceleration"}, _SHM)
    assert acceleration["points"][0][1] == 0.0


@pytest.mark.parametrize(
    "block, question",
    [
        # A frequency the question does not state.
        (_shm(amplitude="5 cm", frequency="3 Hz"), _SHM),
        # A frequency and a period of two oscillations.
        (
            _shm(amplitude="5 cm", frequency="2 Hz", period="0.4 s"),
            "SHM with amplitude 5 cm, frequency 2 Hz and period 0.4 s",
        ),
        # No oscillation in the words.
        (_shm(amplitude="5 cm", frequency="2 Hz"), "a wave of amplitude 5 cm and frequency 2 Hz"),
        # A quantity other than an oscillation's.
        ({**_shm(amplitude="5 cm", frequency="2 Hz"), "y": "energy"}, _SHM),
        # A shown quantity on a law that has only one.
        (
            {"kind": "relation", "law": "ohm", "values": {"resistance": "5 Ω"}, "y": "power"},
            "draw the I-V graph of a 5 Ω resistor from 0 to 10 V",
        ),
    ],
)
def test_shm_and_shown_quantity_refusals(block: dict[str, Any], question: str) -> None:
    assert _graph(block, question) is None


def test_heating_curve_of_ice_to_water_from_unlabelled_constants() -> None:
    """The round's own turn: a bare C and constants with no unit after their labels; a
    follow-up asked to see it."""
    block = _heating(
        mass="100 g", start="-10 C", end="20 C", c_solid="2100", fusion="334000", c_liquid="4200"
    )
    graph = _graph(block, "draw the heating curve", [_ICE])
    assert graph["x_label"] == "Q (kJ)" and graph["y_label"] == "T (°C)"
    points = [tuple(point) for point in graph["points"]]
    # 0.1·2100·10 = 2.1 kJ to 0 °C, 33.4 kJ melting, 0.1·4200·20 = 8.4 kJ to 20 °C.
    for corner in [(0.0, -10.0), (2.1, 0.0), (35.5, 0.0), (43.9, 20.0)]:
        assert any(
            math.isclose(x, corner[0]) and math.isclose(y, corner[1], abs_tol=1e-9)
            for x, y in points
        )
    flat = [x for x, y in points if y == 0.0]
    assert min(flat) == 2.1 and max(flat) == 35.5


def test_heating_curve_of_ice_to_steam_keeps_the_minus_sign() -> None:
    block = _heating(
        mass="2 kg",
        start="−20 °C",
        end="110 °C",
        c_solid="2100 J/kg K",
        fusion="3.34e5 J/kg",
        c_liquid="4200 J/kg°C",
        vaporization="2.26 MJ/kg",
        c_gas="2010 J/(kg K)",
    )
    graph = _graph(block, _STEAM)
    assert graph["points"][0] == [0.0, -20.0]
    # 84 + 668 + 840 + 4520 + 40.2 kJ.
    assert graph["points"][-1] == [6152.2, 110.0]


def test_a_cooling_curve_and_one_against_time() -> None:
    cooling = _graph(
        _heating(mass="0.5 kg", start="80 °C", end="20 °C", c_liquid="4200 J/kg/K"),
        "0.5 kg of water cools from 80 °C to 20 °C, c = 4200 J/kg/K. heat lost?",
    )
    assert cooling["points"][0] == [0.0, 80.0] and cooling["points"][-1] == [126.0, 20.0]
    heater = _graph(
        {
            **_heating(
                mass="1 kg", start="20 °C", end="100 °C", c_liquid="4200 J/kg/K", power="2 kW"
            ),
            "x": "time",
        },
        "a 2 kW kettle heats 1 kg of water from 20 °C to 100 °C, c = 4200 J/kg/K. how long?",
    )
    assert heater["x_label"] == "t (s)" and heater["points"][-1] == [168.0, 100.0]


def test_waters_own_melting_point_needs_no_statement() -> None:
    block = _heating(
        mass="100 g",
        start="-10 C",
        end="20 C",
        c_solid="2100",
        fusion="334000",
        c_liquid="4200",
        melting="0 C",
    )
    assert _graph(block, "draw the heating curve", [_ICE]) is not None
    block["values"]["melting"] = "5 C"
    assert _graph(block, "draw the heating curve", [_ICE]) is None


@pytest.mark.parametrize(
    "values",
    [
        # Melting on the way with no latent heat.
        {"mass": "100 g", "start": "-10 C", "end": "20 C", "c_solid": "2100", "c_liquid": "4200"},
        # A phase on the way with no specific heat.
        {"mass": "100 g", "start": "-10 C", "end": "20 C", "c_solid": "2100", "fusion": "334000"},
        # A mass the question does not state.
        {
            "mass": "200 g",
            "start": "-10 C",
            "end": "20 C",
            "c_solid": "2100",
            "fusion": "334000",
            "c_liquid": "4200",
        },
    ],
)
def test_heating_curve_refusals(values: dict[str, str]) -> None:
    assert _graph(_heating(**values), "draw the heating curve", [_ICE]) is None


def test_a_stated_constant_the_curve_never_reaches_draws_nothing() -> None:
    question = (
        "200 g of water is heated from 20 °C to 60 °C. c water 4200 J/kg/K, Lv 2.26 MJ/kg. heat?"
    )
    block = _heating(
        mass="200 g", start="20 °C", end="60 °C", c_liquid="4200 J/kg/K", vaporization="2.26 MJ/kg"
    )
    assert _graph(block, question) is None


def test_a_latent_heat_of_no_known_temperature_draws_nothing() -> None:
    question = "0.5 kg of wax at 20 °C is melted and heated to 90 °C. c 2900 J/kg/K, L 200 kJ/kg"
    block = _heating(
        mass="0.5 kg", start="20 °C", end="90 °C", c_solid="2900 J/kg/K", fusion="200 kJ/kg"
    )
    assert _graph(block, question) is None


@pytest.mark.parametrize(
    "text, value, unit",
    [
        ("ice at −20 °C", -20.0, "°C"),
        ("x = −3 m", -3.0, "m"),
        ("Lv 2.26 MJ/kg", 2.26, "MJ/kg"),
        ("heated from 20 C to 80 C", 20.0, "°C"),
    ],
)
def test_stated_values_keep_the_sign_and_read_mj_per_kg(text: str, value: float, unit: str) -> None:
    first = Stated.of(text).left[0]
    assert (first.value, first.unit) == (value, unit)
