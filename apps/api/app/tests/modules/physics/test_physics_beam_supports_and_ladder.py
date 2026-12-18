"""A bar on supports with its own weight, and a ladder against a wall, drawn with their
forces: "draw it" after a uniform beam on two supports and "show the forces" after a ladder
against a smooth wall each drew nothing (physics round, 2026-12-17, T7 #2 and #8)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.physics.force_pictures import force_picture
from app.modules.physics.scene_drawing.figure_read import problem_fences

_BEAM = (
    "a 4 m uniform beam weighing 200 N is supported at its ends. a 500 N person stands 1 m "
    "from the left end. find the support forces"
)
_LADDER = (
    "a 6 m ladder of weight 150 N leans against a smooth wall at 60° to the ground. find the "
    "friction force at the ground"
)
_PERSON = {"gap": "1 m", "forces": [{"size": "500 N", "direction": "down"}]}
_MIDDLE = {"centre": True, "forces": [{"size": "200 N", "direction": "down"}]}


def _drawn(block: dict[str, Any], question: str, earlier: list[str]) -> Any:
    fences = problem_fences([json.dumps(block)], question, earlier, True)
    if not fences:
        return None
    return json.loads(fences[0].removeprefix("```simulation\n").split("\n```")[0])


def _forces(scene: Any) -> dict[str, tuple[float, float]]:
    return {
        vector["label"]: (vector["anchor"][0], vector["dy"])
        for vector in scene["vectors"]
        if vector.get("role") == "force"
    }


@pytest.mark.parametrize(
    "marks",
    [
        [{"support": True}, _PERSON, _MIDDLE, {"at": "4 m", "support": True}],
        # The far support with no distance, at the end the words put it.
        [{"support": True}, _PERSON, _MIDDLE, {"support": True}],
        # The read's own distance to the middle, and its ends read as a pivot or named.
        [{"pivot": True}, _PERSON, {**_MIDDLE, "gap": "1 m"}, {"at": "4 m", "support": True}],
        [
            {"name": "left end", "support": True},
            _PERSON,
            _MIDDLE,
            {"name": "right end", "support": True},
        ],
    ],
)
def test_a_uniform_beam_on_two_supports(marks: list[dict[str, Any]]) -> None:
    scene = _drawn({"kind": "beam", "marks": marks}, "draw it", [_BEAM])
    assert scene is not None and scene["type"] == "lever" and scene.get("pivot") is None
    forces = _forces(scene)
    # The bar runs -2 m to 2 m: the person 1 m from the left end, the weight at the middle.
    assert forces["500 N"] == (-1.0, -500.0) and forces["200 N"] == (0.0, -200.0)
    # The supports by moments: R₁ = (500·3 + 200·2)/4 = 475 N, R₂ = 225 N, labelled unknown.
    assert forces["R₁"] == (-2.0, 475.0) and forces["R₂"] == (2.0, 225.0)


@pytest.mark.parametrize(
    "marks, question",
    [
        # The beam's own weight left out.
        ([{"support": True}, _PERSON, {"at": "4 m", "support": True}], _BEAM),
        # A middle of a bar not said to be uniform.
        (
            [{"support": True}, _PERSON, _MIDDLE, {"at": "4 m", "support": True}],
            _BEAM.replace("uniform ", ""),
        ),
        # A far support the read placed by a distance the question never states.
        ([{"support": True}, _PERSON, _MIDDLE, {"gap": "2 m", "support": True}], _BEAM),
        # Supports a bar the words never rest on anything.
        (
            [{"support": True}, _PERSON, _MIDDLE, {"at": "4 m", "support": True}],
            "a 4 m uniform beam weighing 200 N. a 500 N person stands 1 m from the left end.",
        ),
    ],
)
def test_beam_refusals(marks: list[dict[str, Any]], question: str) -> None:
    assert _drawn({"kind": "beam", "marks": marks}, "draw it", [question]) is None


def test_a_ladder_against_a_smooth_wall() -> None:
    block = {"kind": "forces", "body": "ladder", "forces": ["weight", "normal", "friction"]}
    scene = _drawn(block, "show the forces", [_LADDER])
    assert scene is not None and scene["type"] == "free_body"
    labels = {vector["label"] for vector in scene["vectors"]}
    assert labels == {"W", "N₁", "f", "N₂"}
    assert scene["angles"][0]["label"] == "60°"
    foot_x, foot_y, top_x, top_y = scene["beam"]
    assert foot_y == 0.0 and top_x == 0.0 and top_y > 0 and foot_x < 0


@pytest.mark.parametrize(
    "text, labels, angle",
    [
        (
            "a 5 m ladder leans against a rough wall making 20 degrees with the wall. draw the "
            "forces on the ladder",
            {"W", "N₁", "f", "N₂", "f₂"},
            "70°",
        ),
        (
            "a ladder leans against a wall. draw the forces on the ladder",
            {"W", "N₁", "f", "N₂"},
            "θ",
        ),
    ],
)
def test_ladder_walls_and_angles(text: str, labels: set[str], angle: str) -> None:
    picture = force_picture(text)
    assert picture is not None
    assert {vector.label for vector in picture.spec.vectors} == labels
    assert picture.spec.angles[0].label == angle


@pytest.mark.parametrize(
    "text",
    [
        "a painter stands on a ladder leaning against a wall. draw the forces on the ladder",
        "a ladder rests against a wall on a smooth floor. draw the forces on the ladder",
    ],
)
def test_ladders_drawn_otherwise_draw_nothing(text: str) -> None:
    assert force_picture(text) is None
