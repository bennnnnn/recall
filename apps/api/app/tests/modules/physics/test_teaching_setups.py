"""Teaching and requested figures go through the same checked setup builders."""

import json

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec
from app.tests.modules.physics.test_foundation_visuals import read


def scenes(q: str, *blocks: str, asked: bool = False) -> list[SimulationBlockSpec]:
    return [
        SimulationBlockSpec.model_validate_json(f.splitlines()[1])
        for f in problem_fences(blocks, q, [], asked)
    ]


@pytest.mark.parametrize("asked", [False, True])
def test_two_different_systems_share_one_question(asked: bool) -> None:
    q = "I keep mixing up a motor and an electromagnet. What moves in each?"
    rotor, coil = scenes(q, read("motor"), read("coil"), asked=asked)
    assert rotor.schematic and rotor.schematic.tracks
    assert coil.schematic and not coil.schematic.tracks
    assert len(scenes(q, read("motor"), read("motor"), asked=asked)) == 1


@pytest.mark.parametrize("field", [1, -1])
@pytest.mark.parametrize("current", [1, -1])
def test_motor_end_view_respects_force_law(field: int, current: int) -> None:
    pole = "north_left" if field > 0 else "north_right"
    flow = "right_out" if current > 0 else "right_in"
    turn = field * current
    spin = "turns_clockwise" if turn < 0 else "turns_anticlockwise"
    # Any two constraints fix the third.
    for pair in ((pole, flow), (pole, spin), (flow, spin)):
        (spec,) = scenes("Why does a motor turn?", read("motor", " ".join(pair)))
        scene = spec.schematic
        assert scene and spec.alt
        labels = {(c.x, c.text) for c in scene.captions}
        assert (160 - field * 127, "N") in labels
        assert (244, "I out" if current > 0 else "I in") in labels
        assert any(
            s.points == [(160 - field * 29, 29), (160 + field * 29, 29)] for s in scene.strokes
        )
        for side in (-1, 1):
            x = 160 + side * 84
            force = 20 * side * turn
            assert any(s.points == [(x, 96 + force), (x, 96 - force)] for s in scene.strokes)
        # In screen coordinates y grows downward.
        left = scene.tracks[0].samples
        assert left[len(left) // 4][1] == pytest.approx(96 + turn * 56)
        assert ("counterclockwise" in spec.alt) == (turn > 0)


def test_direct_constraints_win_and_conflicting_facts_never_draw() -> None:
    q = "Why does the coil turn clockwise?"
    (spec,) = scenes(q, read("motor"))
    assert spec.alt and "rotates clockwise" in spec.alt
    for roles in ("north_left right_out", "turns_anticlockwise", "north_left north_right", "bad"):
        assert not scenes(q, read("motor", roles))
    assert not scenes("The motor runs at 8 V.", read("motor"))
    assert not scenes("I have 6 kg of ice.", read("matter"))
    assert not scenes("What is a motor?", json.dumps({"kind": "setup", "system": "motor"}))


def test_qualitative_explanation_has_no_fictional_measurements() -> None:
    (spec,) = scenes("How can the jack lift our car?", read("press"))
    assert spec.schematic and not any(
        ch.isdigit() for c in spec.schematic.captions for ch in c.text
    )
    assert not scenes("I applied 450 N.", read("press"))
    assert not scenes("What is a joule?")


@pytest.mark.parametrize("label", ["#4?", "Exercise 12:", "(5)", "9."])
def test_assignment_reference_is_not_a_physical_input(label: str) -> None:
    from app.modules.physics.scene_drawing.quantity_roles import setup_prompt

    q = f"{label} A lift has pistons of 8 cm² and 240 cm², with 90 N on the small one."
    assert setup_prompt(q)
    (spec,) = scenes(q, read("press", "A1 A2 F1"))
    assert spec.alt and "2700 N" in spec.alt
    assert not scenes(q + " Another force is 50 N.", read("press", "A1 A2 F1"))


@pytest.mark.parametrize(
    ("question", "roles"),
    [
        ("Question 7. Cliff 85 m away, echo after 0.5 s.", "distance round_trip"),
        ("Echo travels at 340 m/s, cliff 85 m away.", "speed distance"),
        ("Echo returns in 0.5 s. Speed 340 m/s.", "round_trip speed"),
    ],
)
def test_echo_has_the_same_path_regardless_of_the_unknown(question: str, roles: str) -> None:
    (spec,) = scenes(question, read("echo", roles))
    assert spec.schematic
    labels = {c.text for c in spec.schematic.captions}
    assert {"85 m", "340 m/s   ·   Total time 0.5 s", "Out   0.25 s", "Back   0.25 s"} <= labels


def test_a_known_medium_can_supply_only_a_missing_density() -> None:
    q = "A block of mass 600 g and volume 800 cm³ floats in water."
    (spec,) = scenes(q, read("buoyancy", "mass volume"))
    assert spec.schematic and "75% submerged" in {c.text for c in spec.schematic.captions}
    for medium in ("seawater", "oil", "an unknown liquid"):
        assert not scenes(q.replace("water", medium), read("buoyancy", "mass volume"))
    denser = q + " The fluid density is 1250 kg/m³."
    assert not scenes(denser, read("buoyancy", "mass volume"))
    (given,) = scenes(denser, read("buoyancy", "mass volume fluid"))
    assert given.schematic and "60% submerged" in {c.text for c in given.schematic.captions}


@pytest.mark.parametrize("choice", ["clockwise", "clockwise or anticlockwise"])
def test_proposed_rotation_does_not_override_a_motor_setup(choice: str) -> None:
    q = f"N on the left, right current out of the page. Does it turn {choice}? Draw the end view."
    (spec,) = scenes(q, read("motor", "north_left right_out"))
    assert spec.alt and "counterclockwise" in spec.alt


@pytest.mark.parametrize("solid", ["ice", "steel", "glass"])
def test_water_density_belongs_to_the_fluid(solid: str) -> None:
    q = f"A hollow {solid} cube of mass 90 g and volume 100 cm³ floating in water."
    (spec,) = scenes(q, read("buoyancy", "mass volume"))
    assert spec.schematic and "90% submerged" in {c.text for c in spec.schematic.captions}
    for medium in ("salt water", "oil and water", "mercury"):
        assert not scenes(q.replace("water", medium), read("buoyancy", "mass volume"))


def test_compression_arrow_and_phase_follow_the_direction_of_travel() -> None:
    q = "Compressions 50 cm apart, 15 cycles in 5 s. The wave travels "
    setup = read("longitudinal", "wavelength cycles duration")
    (left,) = scenes(q + "left.", setup)
    (right,) = scenes(q + "in the +x direction.", setup)
    assert left.alt and "move left" in left.alt
    assert left.schematic and right.schematic
    assert any(s.points == [(238, 42), (82, 42)] for s in left.schematic.strokes)
    assert "Compression travels left" in {c.text for c in left.schematic.captions}
    for left_track, right_track in zip(left.schematic.tracks, right.schematic.tracks, strict=True):
        assert left_track.samples[1][0] == pytest.approx(right_track.samples[-1][0])
    assert not scenes(q + "north.", setup)


@pytest.mark.parametrize(
    ("prior", "system", "roles"),
    [
        ("Why does a DC motor rotate?", "motor", ""),
        ("A cube has mass 90 g and volume 100 cm³ in water.", "buoyancy", "mass volume"),
    ],
)
async def test_followup_uses_the_same_setup_for_reader_and_drawing(
    monkeypatch: pytest.MonkeyPatch, prior: str, system: str, roles: str
) -> None:
    from unittest.mock import AsyncMock

    from app.core.config import Settings
    from app.modules.physics.scene_drawing import figure_read

    block = read(system, roles)
    reader = AsyncMock(return_value=[json.loads(block)])
    monkeypatch.setattr(figure_read, "_read_blocks", reader)
    result = await figure_read.draw_physics_figure(
        "Can I see it?", [prior], Settings(figure_read_enabled=True)
    )
    assert reader.await_args and f"* {system}:" in reader.await_args.args[-1]
    assert result and result == problem_fences([block], prior, [], True)[0]
    assert not problem_fences(
        [block], "Can I see it?", [prior, "There is also a 4 kg weight."], True
    )
