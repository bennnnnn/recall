"""Exercise typed model reads through the same entry point that supplies the mobile reply."""

import json

import pytest

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.force_pictures import force_picture
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.schemas.schematic import Schematic


def read(system: str, roles: str = "") -> str:
    return json.dumps({"kind": "setup", "system": system, "roles": roles.split()})


def figure(text: str, system: str, roles: str = "") -> SimulationBlockSpec:
    (fence,) = problem_fences([read(system, roles)], text, [], True)
    return SimulationBlockSpec.model_validate_json(fence.splitlines()[1])


def diagram(text: str, system: str, roles: str = "") -> Schematic:
    s = figure(text, system, roles)
    assert s.schematic and s.alt
    return s.schematic


def captions(s: Schematic) -> list[str]:
    return [c.text for c in s.captions]


@pytest.mark.parametrize(
    ("q", "roles", "result"),
    [
        (
            "Main 12 mm. Mark 7. Resolution 0.1 mm. Error +0.2 mm.",
            "main division step error",
            "12.5",
        ),
        (
            "Error -0.2 mm, resolución 0.1 mm, lectura 1.2 cm, división 7.",
            "error step main division",
            "12.9",
        ),
        (
            "Main 2.3 cm, 6th mark, resolution 0.02 mm, error -0.04 mm.",
            "main division step error",
            "23.16",
        ),
    ],
)
def test_scale_index_and_signed_error(q: str, roles: str, result: str) -> None:
    s = diagram(q, "vernier", roles)
    assert captions(s)[-1] == f"Corrected   {result} mm"
    if result == "12.5":
        main, small, mark = s.strokes
        assert main.points[21][0] == small.points[21][0] == mark.points[0][0]


def test_cylinder_readings_use_one_scale_regardless_of_mention_order() -> None:
    s = diagram("0.25 L → 400 mL", "cylinder", "before after")
    assert s == diagram("Final 400 mL. Inicial 0.25 L.", "cylinder", "after before")
    assert {"250 mL", "400 mL", "Change   +150 mL"} <= set(captions(s))
    heights = [
        155 - line.points[0][1] for line in s.strokes if line.width == 3 and line.ink == "primary"
    ]
    assert heights == pytest.approx([62.5, 100])


def test_position_reversal_and_pause() -> None:
    q = "60 m east in 30 s, rest 10 s, then 60 m west in 20 s."
    description = read("position", "east duration pause west duration")
    (fence,) = problem_fences([description], q, [], True)
    graph = GraphBlockSpec.model_validate_json(fence.splitlines()[1])
    assert graph.points == [[0, 0], [30, 60], [40, 60], [60, 0]]
    assert graph.quantity == "displacement"
    assert problem_fences([description], q, [], False) == [fence]


@pytest.mark.parametrize(
    ("system", "roles", "q"),
    [
        ("position", "east duration south duration", "60 m, 30 s, 10 m, 5 s"),
        ("position", "west duration east", "60 m, 30 s, 10 m"),
        ("vernier", "main division step", "12 mm, 12, 0.1 mm"),
        ("vernier", "main division step", "12 mm, 7, 0.1 kg"),
        ("echo", "speed round_trip", "320 m/s, 2 s, 8 m"),
        ("shadow", "distance height screen", "4 m, 20 cm, 2 m"),
        ("shadow", "distance height height", "4 m, 20 cm, 2 m"),
        ("cylinder", "after before", "0.25 L, 400 mL"),
        ("split_magnet", "", "3 pieces"),
        ("unsupported", "", "Draw."),
    ],
)
def test_unbound_or_inconsistent_setup_cannot_draw(system: str, roles: str, q: str) -> None:
    assert not problem_fences([read(system, roles)], q, [], True)


def test_convection_comes_from_the_boundary_condition() -> None:
    for side, sign in [("left", -1), ("right", 1)]:
        s = diagram("Draw the circulation.", f"convection_{side}")
        a, b = s.tracks[0].samples[:2]
        assert (a[0] - 160) * sign > 0 and b[1] < a[1]


def test_reciprocal_forces_are_on_different_bodies() -> None:
    q = "The box pushes down on the floor. The floor pushes up on the box. Draw forces on the box."
    assert not force_picture(q, asked=False)
    assert [v.label for v in figure(q, "supported").vectors] == ["mg", "N"]
    single = force_picture("A box is pushed on a rough floor.", asked=False)
    assert single and {v.label for v in single.spec.vectors} == {"mg", "N", "F", "f"}


def test_echo_returns_in_the_second_half() -> None:
    s = diagram("0.4 s, 1500 m/s", "echo", "round_trip speed")
    assert "300 m" in captions(s)
    a, b = s.tracks
    assert a.samples[0][0] == 44 and b.samples[len(b.samples) // 2][0] == 276
    assert all((p[2] > 0) != (r[2] > 0) for p, r in zip(a.samples, b.samples, strict=True))


def test_shadow_accepts_both_distance_references() -> None:
    s = diagram("4 m, 20 cm, 2 m", "shadow", "distance height gap")
    assert s == diagram("6 m, 4 m, 20 cm", "shadow", "screen distance height")
    assert "Shadow   0.3 m" in captions(s)


def test_density_is_independent_of_units_and_order() -> None:
    q = "1000 kg/m³, 80 g, 0.7 g/cm³, 100 cm³"
    roles = "fluid mass second volume"
    assert {"80% submerged", "Sinks"} <= set(captions(diagram(q, "buoyancy", roles)))
    assert "Neutral" in captions(diagram(q.replace("80 g", "100 g"), "buoyancy", roles))


def test_poles_and_winding_examples() -> None:
    split = diagram("Show the pieces.", "split_magnet")
    assert captions(split).count("N") == captions(split).count("S") == 2
    assert {"N", "S"} <= set(captions(diagram("Show the current.", "coil")))


def test_bank_uses_counted_parts() -> None:
    q = "Draw a 12 V battery with three identical 4 ohm lamps in series."
    circuit = figure(q, "lamps").circuit
    assert circuit and circuit.load.series and len(circuit.load.series) == 3
    assert circuit.source.label == "12 V"
    assert all(p.label == "4 Ω" and p.part == "bulb" for p in circuit.load.series)
    assert not problem_fences([read("lamps")], q + " Add a switch.", [], True)
