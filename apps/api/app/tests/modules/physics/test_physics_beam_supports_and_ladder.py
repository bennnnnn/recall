"""A bar on supports with its own weight, and a ladder against a wall, drawn with their
forces: "draw it" after a uniform beam on two supports and "show the forces" after a ladder
against a smooth wall each drew nothing (physics round, 2026-12-17, T7 #2 and #8)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.physics.extract import needs_physics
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


# Review of #3125, round 1.


@pytest.mark.parametrize(
    "question, gap, place",
    [
        (
            "A 4 m uniform beam weighing 200 N is supported at its ends. A 500 N person stands "
            "1 m from the left end and a 300 N load hangs 1 m to the right of the centre.",
            "1 m",
            1.0,
        ),
        (
            "A 4 m uniform beam weighing 200 N is supported at its ends. A 500 N person stands "
            "1 m from the left end and a 300 N load hangs 0.5 m to the right of the centre.",
            "0.5 m",
            0.5,
        ),
    ],
)
def test_a_gap_from_the_middle_is_measured_from_the_middle(
    question: str, gap: str, place: float
) -> None:
    load = {"gap": gap, "forces": [{"size": "300 N", "direction": "down"}]}
    marks = [{"support": True}, _PERSON, _MIDDLE, load, {"support": True}]
    scene = _drawn({"kind": "beam", "marks": marks}, "draw it", [question])
    assert scene is not None
    forces = _forces(scene)
    assert forces["300 N"][0] == place and forces["200 N"][0] == 0.0
    # Moments about the left end: R₂·4 = 500·1 + 200·2 + 300·(2 + place).
    right = (500 * 1 + 200 * 2 + 300 * (2 + place)) / 4
    assert forces["R₂"] == (2.0, right) and forces["R₁"] == (-2.0, 1000 - right)


def test_the_beams_own_weight_is_its_own_value() -> None:
    question = (
        "A 4 m uniform beam weighing 200 N carries a 500 N load 1 m from the left end and is "
        "supported at its ends."
    )
    swapped = [
        {"support": True},
        {"gap": "1 m", "forces": [{"size": "200 N", "direction": "down"}]},
        {"centre": True, "forces": [{"size": "500 N", "direction": "down"}]},
        {"support": True},
    ]
    assert _drawn({"kind": "beam", "marks": swapped}, "draw it", [question]) is None
    right = [
        {"support": True},
        {"gap": "1 m", "forces": [{"size": "500 N", "direction": "down"}]},
        _MIDDLE,
        {"support": True},
    ]
    assert _drawn({"kind": "beam", "marks": right}, "draw it", [question]) is not None


def test_a_single_end_pivot_stays_a_pivot() -> None:
    question = "A force of 40 N acts downwards at the end of a 0.3 m spanner. Find the moment about the nut."
    marks = [
        {"pivot": True},
        {"gap": "0.3 m", "forces": [{"size": "40 N", "direction": "down"}]},
    ]
    scene = _drawn({"kind": "beam", "marks": marks}, "draw it", [question])
    assert scene is not None and scene.get("pivot") is not None


@pytest.mark.parametrize(
    "text, angle",
    [
        (
            "A uniform ladder leans at 25° to a smooth wall on rough ground. Draw the forces on "
            "the ladder.",
            "65°",
        ),
        (
            "A ladder leans at 30° to the vertical wall on the floor. Draw the forces on the ladder.",
            "60°",
        ),
    ],
)
def test_a_ladders_angle_is_to_what_follows_it_first(text: str, angle: str) -> None:
    picture = force_picture(text)
    assert picture is not None and picture.spec.angles[0].label == angle


@pytest.mark.parametrize(
    "text, labels",
    [
        (
            "A ladder leans against a wall. There is no friction between the ladder and the "
            "wall. Draw the forces on the ladder.",
            {"W", "N₁", "f", "N₂"},
        ),
        (
            "A ladder leans against a wall. The friction at the wall is negligible. Draw the "
            "forces on the ladder.",
            {"W", "N₁", "f", "N₂"},
        ),
        (
            "A ladder leans against a wall on rough ground. Neglect friction at the wall. Draw "
            "the forces on the ladder.",
            {"W", "N₁", "f", "N₂"},
        ),
        (
            "A ladder leans against a wall; the coefficient of friction at the wall is 0.3. Draw "
            "the forces on the ladder.",
            {"W", "N₁", "f", "N₂", "f₂"},
        ),
        (
            "A uniform ladder stands on rough ground against a smooth wall. Draw the forces on "
            "the ladder.",
            {"W", "N₁", "f", "N₂"},
        ),
        (
            "A ladder is standing against a smooth wall. Draw the forces on the ladder.",
            {"W", "N₁", "f", "N₂"},
        ),
    ],
)
def test_a_ladders_wall_friction_as_the_words_say(text: str, labels: set[str]) -> None:
    picture = force_picture(text)
    assert picture is not None
    assert {vector.label for vector in picture.spec.vectors} == labels


@pytest.mark.parametrize(
    "text",
    [
        "A 4 m ladder leans against a smooth wall at 60° to the ground with a 10 kg mass hanging "
        "from its top rung. Draw the forces on the ladder.",
        "A 20 kg crate is placed on the middle rung of a ladder leaning against a smooth wall. "
        "Draw the forces on the ladder.",
        "A ladder leans against a smooth wall. A 70 kg weight is attached at its top. Draw the "
        "forces on the ladder.",
        "A non-uniform 6 m ladder has its centre of gravity 2 m from its foot and leans against "
        "a smooth wall. Draw the forces on the ladder.",
        "A ladder leans against a wall. Draw the forces on the wall.",
        "A ladder leans against a wall. Find the friction at the wall. Draw the forces on the "
        "ladder.",
    ],
)
def test_a_ladder_its_picture_would_misdraw_draws_nothing(text: str) -> None:
    assert force_picture(text) is None


# Review of #3125, round 2: draw only the setup the server accounts for whole.


@pytest.mark.parametrize(
    "text",
    [
        "Show me how special forces breach a wall with a ladder.",
        "A car is parked by a wall beside a ladder. Draw the forces on the car.",
    ],
)
def test_a_ladder_beside_another_ask_is_not_drawn(text: str) -> None:
    picture = force_picture(text)
    assert picture is None or not picture.spec.beam
    # A ladder's picture never makes a turn physics that was not (``needs_physics``).
    assert needs_physics(text) is (picture is not None)


def test_a_ladders_own_picture_routes_no_turn() -> None:
    text = "A ladder leans against a smooth wall at 60° to the ground. Draw the forces on it."
    assert force_picture(text) is not None and not needs_physics(text)


@pytest.mark.parametrize(
    "text, angle",
    [
        # An angle with no reference joined to it is θ, never the wall's after "against".
        (
            "A 5 m ladder inclined at 60° leans against a smooth wall. Draw the forces on the "
            "ladder.",
            "θ",
        ),
        (
            "A ladder leans against a smooth wall at an angle of 60° between the ladder and the "
            "ground. Draw the forces on the ladder.",
            "60°",
        ),
    ],
)
def test_a_ladders_angle_needs_its_reference(text: str, angle: str) -> None:
    picture = force_picture(text)
    assert picture is not None and picture.spec.angles[0].label == angle


@pytest.mark.parametrize(
    "text, labels",
    [
        (
            "A ladder leans against a wall. The coefficient of friction between the ladder and "
            "the ground is 0.4, and between the ladder and the wall is 0.3. Draw the forces on "
            "the ladder.",
            {"W", "N₁", "f", "N₂", "f₂"},
        ),
        (
            "A ladder leans against a smooth wall with a coefficient of static friction of 0.5 "
            "at the floor. Draw the forces on the ladder.",
            {"W", "N₁", "f", "N₂"},
        ),
        (
            "A ladder leans against a rough vertical wall on rough ground. Draw the forces on "
            "the ladder.",
            {"W", "N₁", "f", "N₂", "f₂"},
        ),
        (
            "A ladder leans against a wall. The wall's coefficient is 0.3 and the ground's is "
            "0.4. Draw the forces on the ladder.",
            {"W", "N₁", "f", "N₂", "f₂"},
        ),
        (
            "The ladder stands against the wall. Draw the forces on the ladder.",
            {"W", "N₁", "f", "N₂"},
        ),
    ],
)
def test_each_friction_statement_binds_to_its_surface(text: str, labels: set[str]) -> None:
    picture = force_picture(text)
    assert picture is not None
    assert {vector.label for vector in picture.spec.vectors} == labels


@pytest.mark.parametrize(
    "text",
    [
        "A ladder rests on a smooth horizontal floor against a smooth wall. Draw the forces on "
        "the ladder.",
        "A ladder leans against a smooth wall. There is no friction between the ladder and the "
        "floor. Draw the forces on the ladder.",
        "A student stands on a ladder leaning against a smooth wall. Draw the forces on the "
        "ladder.",
        "A ladder leans against a smooth wall and its foot is tied to the wall by a rope. Draw "
        "the forces on the ladder.",
        "A ladder carrying a mass of 10 kg leans against a smooth wall. Draw the forces on the "
        "ladder.",
        "A ladder leans against a smooth wall. Its weight acts at a point 2 m from its foot. "
        "Draw the forces on the ladder.",
        # Friction no surface takes, or values matched by their order.
        "A ladder leans against a wall with μ = 0.4. Draw the forces on the ladder.",
        "A ladder leans against a smooth wall. The coefficients of friction at the ground and "
        "the wall are 0.4 and 0.3 respectively. Draw the forces on the ladder.",
        "A ladder leans against a wall. Draw the free-body diagrams of the ladder.",
    ],
)
def test_a_ladder_the_server_cannot_account_for_draws_nothing(text: str) -> None:
    assert force_picture(text) is None


def _beam(marks: list[dict[str, Any]], question: str) -> dict[str, tuple[float, float]] | None:
    scene = _drawn({"kind": "beam", "marks": marks}, "draw it", [question])
    return None if scene is None else _forces(scene)


def _down(size: str, **mark: Any) -> dict[str, Any]:
    return {**mark, "forces": [{"size": size, "direction": "down"}]}


def test_a_distance_from_the_right_end_is_the_last_gap() -> None:
    question = (
        "A 6 m uniform beam weighing 200 N is supported at its ends. A 500 N person stands 1 m "
        "from the right end."
    )
    middle = _down("200 N", centre=True)
    wrong = [{"support": True}, middle, _down("500 N", gap="1 m"), {"support": True}]
    assert _beam(wrong, question) is None
    right = [{"support": True}, middle, _down("500 N"), {"gap": "1 m", "support": True}]
    forces = _beam(right, question)
    assert forces is not None and forces["500 N"] == (2.0, -500.0)
    # Moments about the left end: R₂·6 = 200·3 + 500·5.
    assert forces["R₂"][1] == pytest.approx(3100 / 6, abs=1e-3)
    assert forces["R₁"][1] == pytest.approx(700 - 3100 / 6, abs=1e-3)


@pytest.mark.parametrize("way", ["down", "up"])
def test_an_applied_force_needs_its_direction_written(way: str) -> None:
    question = (
        "A light 4 m plank is hinged at its left end. A 200 N box rests 2 m from the left end. "
        "A man lifts the right end with a force of 100 N."
    )
    lift = {"at": "4 m", "forces": [{"size": "100 N", "direction": way}]}
    assert _beam([{"pivot": True}, _down("200 N", gap="2 m"), lift], question) is None


def test_a_loaded_support_still_pushes_up() -> None:
    question = (
        "A uniform 4 m beam weighing 200 N is supported at its ends. A 300 N load hangs at the "
        "right end and a 500 N person stands 1 m from the left end."
    )
    marks = [
        {"support": True},
        _down("500 N", gap="1 m"),
        _down("200 N", centre=True),
        _down("300 N", support=True),
    ]
    forces = _beam(marks, question)
    assert forces is not None and forces["300 N"] == (2.0, -300.0)
    # R₂·4 = 500·1 + 200·2 + 300·4.
    assert forces["R₂"] == (2.0, 525.0) and forces["R₁"] == (-2.0, 475.0)


def test_a_load_the_bar_carries_is_not_its_weight() -> None:
    question = (
        "A uniform 4 m rod carrying a mass of 3 kg at its right end is supported at its ends."
    )
    marks = [{"support": True}, _down("3 kg", centre=True), {"support": True}]
    assert _beam(marks, question) is None


def test_supports_are_not_sized_for_a_place_never_stated() -> None:
    question = (
        "A 4 m uniform beam weighing 200 N is supported at its ends. A 500 N person stands at a "
        "distance x from the left end. Find x if the supports carry equal force."
    )
    marks = [
        {"support": True},
        _down("500 N", gap="x"),
        _down("200 N", centre=True),
        {"support": True},
    ]
    forces = _beam(marks, question)
    assert forces is not None and forces["R₁"][1] == forces["R₂"][1]


def test_a_crowbar_with_no_effort_stated_draws_nothing() -> None:
    """ "I push 1.35 m from it" gives the effort no size and no letter, and neither distance
    from the fulcrum says its side: nothing in the words places the effort's arrow."""
    question = (
        "crowbar: the load of 1200 N is 0.15 m from the fulcrum and I push 1.35 m from it. "
        "effort needed and mechanical advantage?"
    )
    marks = [_down("1200 N"), {"pivot": True, "gap": "0.15 m"}, _down("E", gap="1.35 m")]
    assert _beam(marks, question) is None
