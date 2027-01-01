"""Pressure-volume work and requested units at the actual reply boundary."""

from __future__ import annotations

import json

import pytest

from app.core.config import Settings
from app.modules.physics import build_verified_physics_block, extract_physics_intent
from app.modules.physics.ask import asked_unit
from app.modules.physics.scene_drawing.figure_read import problem_fences


def test_pressure_keeps_requested_units_before_a_stated_constant() -> None:
    intent = extract_physics_intent(
        "An ideal gas has 2 moles at 300 K in 0.050 m³. Find its pressure in kPa using R = 8.314 J/(mol K)."
    )
    assert intent and intent.asked_unit == "kPa"
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "99.77 kPa"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Find its speed in km/h assuming constant acceleration.", "km/h"),
        ("What is the energy in kJ rounded to 3 significant figures?", "kJ"),
        ("Calculate the distance in cm with all steps.", "cm"),
        ("Find the time in kPa using that equation.", None),
        ("Find the distance in metres per unknown unit.", None),
    ],
)
def test_attached_output_units(text: str, expected: str | None) -> None:
    assert asked_unit(text) == expected


@pytest.mark.parametrize(
    ("text", "initial", "final", "pressure", "work"),
    [
        (
            "A gas expands at a constant pressure of 150 kPa from 2 L to 5 L and absorbs 900 J of heat. (a) Find the work done by the gas. (b) Find its change in internal energy. Draw a P-V diagram showing the work.",
            2,
            5,
            150,
            450,
        ),
        (
            "A gas expands from 2 L to 5 L at constant pressure 150 kPa. Find the work, then draw a P-V graph.",
            2,
            5,
            150,
            450,
        ),
        (
            "A gas expands from 2 L to 5 L at a constant pressure of 150 kPa. No heat is lost. Plot the PV graph.",
            2,
            5,
            150,
            450,
        ),
        (
            "A gas is compressed from 6 L to 2 L at constant pressure 100 kPa. Draw its PV graph.",
            6,
            2,
            100,
            -400,
        ),
        (
            "A gas expands from 0.001 m³ to 3 L at constant pressure 200000 Pa. Draw a pressure-volume diagram.",
            1,
            3,
            200,
            400,
        ),
    ],
)
def test_area_and_playback_follow_the_order_of_states(
    text: str, initial: int, final: int, pressure: int, work: int
) -> None:
    (fence,) = problem_fences([], text, [], True)
    graph = json.loads(fence.split("\n")[1])
    assert graph["shade_to_zero"] is True
    assert graph["title"] == f"Work by gas = {work} J"
    assert graph["points"][0] == [initial, pressure]
    assert graph["points"][-1] == [final, pressure]
    assert all(p == pressure for v, p in graph["points"])
    assert graph["x_min"] == min(initial, final)
    assert graph["x_max"] == max(initial, final)
    assert not problem_fences([], text, [], False)
    assert not problem_fences([], text, ["Now change the pressure."], True)


@pytest.mark.parametrize(
    "setup",
    [
        "from 2 L to 5 L at pressure 150 kPa that isn't held constant",
        "from 2 L to 5 L at constant pressure of 150 kPa (gauge)",
        "from 2 L to 5 L at constant pressure 150 kPa above atmospheric pressure",
        "from 2 L to 5 L at constant pressure 150 kPa, followed by cooling at constant volume",
        "from 2 L to 5 L at constant pressure 150 kPa and is compressed back to its initial state",
        "from 2 L to 5 L at non-constant pressure, initially 150 kPa",
        "from 2 L to 5 L at nonconstant pressure, initially 150 kPa",
        "from 2 L to 5 L at 150 kPa but not at constant pressure",
        "from 2 L to 5 L at 150 kPa in a non-isobaric process",
        "from 2 L to 5 L at constant pressure 150 kPa then returns to the start",
        "from 2 L to 5 L at constant pressure 150 kPa, then cools. Then graph it",
        "at constant temperature from 2 L to 5 L with initial pressure 150 kPa",
        "at constant pressure 200 kPa with volumes 2 L and 5 L",
        "at constant pressure 200 kPa from 2 L to 5 L then back to 2 L",
        "at constant pressure 200 kPa from 2 L to 5 L and another pressure 100 kPa",
        "at constant pressure 200 kPa from 2 L to 5 L at 300 K",
    ],
)
def test_ambiguous_or_incomplete_isobar_has_no_area(setup: str) -> None:
    assert not problem_fences([], f"A gas expands {setup}. Draw a P-V graph.", [], True)


@pytest.mark.parametrize(
    "constraint",
    [
        "non-constant pressure, initially 150 kPa",
        "constant pressure of 150 kPa (gauge)",
        "constant pressure 150 kPa followed by cooling at constant volume",
        "150 kPa in a non-isobaric expansion",
    ],
)
def test_no_checked_work_for_an_unsupported_process(constraint: str) -> None:
    q = f"A gas expands from 2 L to 5 L at {constraint}. Draw a P-V graph. Can I find the exact work?"
    intent = extract_physics_intent(q)
    assert intent is None or intent.physics_op != "isobaric_work"
    assert not problem_fences([], q, [], True)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reference", ["(gauge)", "above atmospheric pressure", "relative to ambient"]
)
async def test_reference_pressure_reaches_the_unverified_reply(reference: str) -> None:
    from app.modules.physics.prompt import build_physics_augmentation

    q = f"A gas expands from 2 L to 5 L at constant pressure 150 kPa {reference}. Find the work."
    note, block, _, _ = await build_physics_augmentation(q, Settings(), needs_subject=True)
    assert block is None
    assert note and "absolute pressure" in note and "reference pressure" in note


@pytest.mark.parametrize(
    "asked", ["the change in temperature in °C with all steps", "the temperature rise in °C"]
)
def test_a_temperature_change_in_celsius_moves_no_zero(asked: str) -> None:
    intent = extract_physics_intent(
        f"A 1 kg object absorbs 42000 J. Its specific heat capacity is 4200 J/kg/K. Find {asked}."
    )
    assert intent
    block = build_verified_physics_block(intent, Settings(math_tools_enabled=True))
    assert block and block.canonical_answer == "10 °C"


def test_heated_and_expands_is_one_isobar() -> None:
    setup = "A gas is heated and expands from 2 L to 5 L at constant pressure 150 kPa. "
    intent = extract_physics_intent(setup + "Find the work.")
    assert intent and intent.physics_op == "isobaric_work"
    assert problem_fences([], setup + "Find the work. Draw a P-V graph.", [], True)
    assert not problem_fences([], setup + "Using PV=nRT, draw a V-T graph.", [], True)


def test_a_temperature_found_from_a_stated_change_keeps_its_zero() -> None:
    from app.core.config import get_settings
    from app.modules.physics.block import build_verified_physics_block
    from app.modules.physics.catalog import formula_spec
    from app.modules.physics.schemas import PhysicsIntent

    spec = formula_spec("linear_expansion_temperatures")
    assert spec is not None
    intent = PhysicsIntent(
        kind=spec.kind,
        physics_op=spec.id,
        operation="solve",
        physics_params={"L0": 2, "alpha": 1e-5, "temp_initial": 300, spec.id: 0.001},
        physics_units={"L0": "m", "alpha": "1/K", "temp_initial": "K", spec.id: "m"},
        asked_unit="°C",
    )
    block = build_verified_physics_block(intent, get_settings())
    assert block is not None and block.canonical_answer == "76.85 °C"
