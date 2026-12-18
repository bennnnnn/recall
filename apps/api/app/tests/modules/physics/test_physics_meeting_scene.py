"""Two bodies moving toward each other, walked by the server to where they meet: "draw it"
after "two cars start 500 m apart and drive toward each other at 20 m/s and 30 m/s. when and
where do they meet?" drew nothing (physics round, 2026-12-17, T1 #8)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences

_CARS = (
    "two cars start 500 m apart and drive toward each other at 20 m/s and 30 m/s. when and "
    "where do they meet?"
)
_BLOCK = {
    "kind": "scene",
    "scene": "meeting",
    "values": {"distance": "500 m", "speed1": "20 m/s", "speed2": "30 m/s"},
}


def _scene(
    question: str, earlier: list[str], block: dict[str, Any] = _BLOCK, asked: bool = True
) -> Any:
    fences = problem_fences([json.dumps(block)], question, earlier, asked)
    if not fences:
        return None
    assert fences[0].startswith("```simulation\n")
    return json.loads(fences[0].removeprefix("```simulation\n").split("\n```")[0])


@pytest.mark.parametrize("ask", ["draw it", "animate it", "show me the motion"])
def test_two_cars_meeting_walk_to_where_they_meet(ask: str) -> None:
    scene = _scene(ask, [_CARS])
    assert scene is not None and len(scene["bodies"]) == 2
    first, second = (body["path"] for body in scene["bodies"])
    # They meet after 10 s, 200 m from the first car's start: both end at one place.
    assert first[0][0] != second[0][0] and abs(first[-1][0] - second[-1][0]) < 1e-6


def test_the_speeds_in_either_order() -> None:
    block = {**_BLOCK, "values": {"distance": "500 m", "speed1": "30 m/s", "speed2": "20 m/s"}}
    assert _scene("draw it", [_CARS], block) is not None


@pytest.mark.parametrize(
    "earlier, block",
    [
        # A chase is another motion.
        (
            ["a car 500 m behind a truck catches up at 30 m/s; the truck drives at 20 m/s. when?"],
            {**_BLOCK, "values": {"distance": "500 m", "speed1": "30 m/s", "speed2": "20 m/s"}},
        ),
        # A start 2 s later the scene would leave out.
        (
            [
                "two cars start 500 m apart and drive toward each other at 20 m/s and 30 m/s. "
                "where do they meet if the second starts 2 s later?"
            ],
            _BLOCK,
        ),
        # A speed the asking sentence changes: steady speeds are the scene's whole setup.
        (
            [
                "two cars start 500 m apart and drive toward each other at 20 m/s and 30 m/s. "
                "where do they meet if the second one brakes?"
            ],
            _BLOCK,
        ),
        (
            [
                "two cars start 500 m apart and drive toward each other at 20 m/s and 30 m/s. "
                "when do they meet if the first speeds up?"
            ],
            _BLOCK,
        ),
        # A delay written with its unit, in an asking sentence (review of #3124).
        (
            [
                f"{_CARS[: _CARS.index(' when')]} When do they meet when the second leaves 2 s later?"
            ],
            _BLOCK,
        ),
        ([f"{_CARS[: _CARS.index(' when')]} Where do they meet given a 2 s head start?"], _BLOCK),
        # Words that change the setup in an asking sentence, with no value in them.
        ([_CARS, "what if the first car were twice as fast?"], _BLOCK),
        (
            [
                f"{_CARS[: _CARS.index(' when')]} When and where do they meet if instead they "
                "travel away from each other?"
            ],
            _BLOCK,
        ),
        # A pair the words never send toward each other.
        (["two cars are 500 m apart, at 20 m/s and 30 m/s. when and where do they meet?"], _BLOCK),
        # A distance the question does not state.
        (
            [_CARS],
            {**_BLOCK, "values": {"distance": "600 m", "speed1": "20 m/s", "speed2": "30 m/s"}},
        ),
    ],
)
def test_other_motions_draw_nothing(earlier: list[str], block: dict[str, Any]) -> None:
    assert _scene("draw it", earlier, block) is None


def test_a_question_not_asking_to_see_reads_no_setup_of_its_own() -> None:
    assert _scene(_CARS, [], asked=False) is None


@pytest.mark.parametrize(
    "question",
    [
        "A ball is thrown at 20 m/s at 30 degrees above the horizontal. If we ignore air "
        "resistance where is it after 2 s?",
        "A ball is thrown at 20 m/s at 30 degrees above the horizontal. Assuming no air "
        "resistance where is it after 2 s?",
    ],
)
def test_a_condition_that_ends_before_the_ask_leaves_the_asked_time(question: str) -> None:
    """Review of #3124: the time an ask names after an "if" clause is asked about, not a
    condition of the setup, so the projectile is still drawn."""
    block = {"kind": "scene", "scene": "projectile", "values": {"speed": "20 m/s", "angle": "30°"}}
    scene = _scene("draw it", [question], block)
    assert scene is not None and scene["type"] == "projectile_motion"
