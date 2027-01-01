"""One physical orientation for solved waves and student-requested diagrams."""

from __future__ import annotations

import json

import pytest

from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solver import solve_physics
from app.modules.physics.wave_direction import wave_direction


def _scene(question: str, *blocks: str) -> SimulationBlockSpec:
    (fence,) = problem_fences(blocks, question, [], True)
    return SimulationBlockSpec.model_validate_json(fence.split("\n")[1])


@pytest.mark.parametrize(
    "direction",
    [
        "to the left",
        "from right to left",
        "right to left",
        "right-to-left",
        "leftwards",
        "along the negative x-axis",
        "in the −x direction",
    ],
)
def test_solved_wave_reverses_phase_only(direction: str) -> None:
    def solve(travel: str) -> SimulationBlockSpec:
        question = (
            f"A wave travels {travel} at 8 m/s and has a wavelength of 4 m. What is its frequency?"
        )
        intent = extract_physics_intent(question)
        assert intent is not None
        result = solve_physics(intent)
        assert result.quantities[0].value == 2
        (scene,) = result.simulation_specs
        return scene

    left, right = solve(direction), solve("to the right")
    assert left.wave and right.wave
    assert left.wave.x == right.wave.x
    assert left.wave.frames == [right.wave.frames[0], *reversed(right.wave.frames[1:])]
    assert left.wave.frames[1][0] > 0 > right.wave.frames[1][0]
    assert left.vectors == right.vectors
    assert "left" in (left.alt or "")


def test_measured_and_illustrative_waves_obey_direction() -> None:
    block = json.dumps({"kind": "wave", "wavelength": "4 m", "amplitude": "20 cm"})
    question = "Draw a left-moving wave with wavelength 4 m and amplitude 20 cm."
    scene = _scene(question, block)
    assert scene.wave and scene.wave.frames[1][0] > 0
    assert "20 cm" in (scene.alt or "")
    generic = json.dumps({"kind": "illustration", "of": "wave"})
    drawing = _scene("Show a transverse wave propagating left.", generic)
    assert drawing.wave and drawing.wave.frames[1][0] > 0
    assert not problem_fences([generic], "Show waves moving left and moving right.", [], True)
    assert wave_direction("A wave travelling left-to-right.") == "right"
    assert wave_direction("The point at the left end moves right now.") is None


@pytest.mark.parametrize(
    ("ends", "mode", "nodes", "antinodes"),
    [
        ("pipe closed at one end and open at the other", "fundamental", [0], [0.85]),
        (
            "pipe open at one end and closed at the other end",
            "first overtone",
            [0, 1.7 / 3],
            [0.85 / 3, 0.85],
        ),
        ("pipe open at both ends", "1st overtone", [0.85 / 4, 0.85 * 3 / 4], [0, 0.425, 0.85]),
        (
            "string fixed at both ends",
            "second overtone",
            [0, 0.85 / 3, 1.7 / 3, 0.85],
            [0.85 / 6, 0.425, 0.85 * 5 / 6],
        ),
    ],
)
def test_displacement_without_model_block(
    ends: str, mode: str, nodes: list[float], antinodes: list[float]
) -> None:
    question = f"A 0.85 m {ends} has a wave speed of 340 m/s. Animate its {mode}."
    wave = _scene(question).wave
    assert wave
    assert wave.nodes == pytest.approx(nodes, abs=0.00001)
    assert wave.antinodes == pytest.approx(antinodes, abs=0.00001)
    assert not problem_fences([], question, [], False)


def test_overtone_block_checked_against_end_conditions() -> None:
    question = "Draw its first overtone."
    setup = ["A 0.85 m pipe is closed at one end."]

    def draw(n: int) -> list[str]:
        block = json.dumps(
            {"kind": "standing_wave", "holder": "closed_pipe", "length": "0.85 m", "harmonics": [n]}
        )
        return problem_fences([block], question, setup, True)

    assert draw(3)
    assert not draw(1)
    assert not draw(2)
    setup[0] = "A 0.85 m pipe closed at one end has a fundamental frequency of 100 Hz."
    assert draw(3)
    assert not draw(1)


@pytest.mark.parametrize(
    "setup",
    [
        "a 1 m pipe closed at one end and open at both ends",
        "a 1 m pipe",
        "a 1 m string fixed at one end",
        "a 1 m pipe open at both ends with wavelength 0.5 m",
        "an open pipe with wavelength 1 m",
        "an open pipe of diameter 0.04 m",
        "a closed pipe 0.5 m long with pressure nodes",
        "a closed pipe 0.2 m long and a second one 0.3 m long",
    ],
)
def test_no_guess_on_unsupported_setup(setup: str) -> None:
    question = f"Draw the fundamental for {setup}. Wave speed is 340 m/s."
    assert not problem_fences([], question, [], True)
