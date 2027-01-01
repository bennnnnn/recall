"""An interface diagram can show a supercritical ray without a fictitious refraction."""

from __future__ import annotations

import json
import math

import pytest

from app.modules.physics.scene_drawing.figure_read import problem_fences
from app.modules.physics.schemas import SimulationBlockSpec


@pytest.mark.parametrize(
    ("source", "target", "degrees"), [(1.5, 1, 50), (1.33, 1.0, 55), (2.4, 1.45, 45)]
)
def test_internal_reflection_stays_inside(source: float, target: float, degrees: int) -> None:
    q = (
        f"A ray goes from a material (n = {source}) into another (n = {target}). "
        f"At an angle of incidence of {degrees} degrees what happens? "
        f"Draw the ray at {degrees} degrees."
    )
    description = json.dumps(
        {
            "kind": "scene",
            "scene": "refraction",
            "values": {
                "angle": f"{degrees} degrees",
                "index": str(target),
                "index_from": str(source),
            },
        }
    )
    for blocks in ([], [description]):
        (fence,) = problem_fences(blocks, q, [], True)
        scene = SimulationBlockSpec.model_validate_json(fence.split("\n")[1])
        assert scene.optics and scene.optics.element == "interface"
        assert scene.optics.media == [f"n = {source:g}", f"n = {target:g}"]
        (ray,) = scene.optics.rays
        start, hit, end = ray.points
        assert hit == [0, 0] and start[1] == end[1] > 0 and -start[0] == end[0] > 0
        # The transport rounds each coordinate to six significant figures.
        expected = math.radians(degrees)
        assert end == pytest.approx([2 * math.sin(expected), 2 * math.cos(expected)], rel=5e-6)
        assert [a.label for a in scene.angles] == [f"{degrees}°"] * 2
        assert [a.role for a in scene.angles] == ["given", "result"]
        assert scene.title_key == "internal_reflection"
    assert not problem_fences([], q, [], False)
    assert not problem_fences([], q, ["Change the medium."], True)


@pytest.mark.parametrize(
    "given",
    [
        "from glass (n=1.5) to air (n=1) at 30 degrees to the normal",
        "from glass (n=1.5) to air (n=1) at 41.810314895778596 degrees to the normal",
        "from air (n=1) to glass (n=1.5) at 60 degrees to the normal",
        "from glass (n=1.5) to air (n=1) at 60 degrees to the surface",
        "from glass (n=1.5) to air at 55 degrees to the normal",
        "from glass (n=1.5) into air (n=1) at 55 degrees and 65 degrees to the normal",
        "from glass (n=1.5) into air (n=1) at 95 degrees to the normal",
        "from glass (n=1.5) into air (n=1) at 60 degrees",
    ],
)
def test_no_reflected_path_for_an_incomplete_or_transmitting_setup(given: str) -> None:
    assert not problem_fences([], f"Light goes {given}. Draw the ray.", [], True)


@pytest.mark.parametrize(
    "given",
    [
        "The refracted ray is at",
        "The angle of refraction is",
        "The transmitted beam makes an angle of",
        "The outgoing transmitted ray is at",
        "The transmitted ray makes an angle, measured from the normal, of",
        "The emerging ray makes an angle of",
    ],
)
@pytest.mark.parametrize("degrees", [30, 60])
def test_inverse_snell_ray(given: str, degrees: int) -> None:
    q = (
        f"Light goes from glass (n=1.5) into air (n=1). {given} {degrees} degrees to the normal. "
        "Find the angle of incidence and draw the ray."
    )
    wrong = json.dumps(
        {
            "kind": "scene",
            "scene": "refraction",
            "values": {"angle": f"{degrees} degrees", "index": "1", "index_from": "1.5"},
        }
    )
    for blocks in ([], [wrong]):
        (fence,) = problem_fences(blocks, q, [], True)
        scene = SimulationBlockSpec.model_validate_json(fence.split("\n")[1])
        assert scene.optics
        start, hit, end = scene.optics.rays[0].points
        assert start[1] > 0 > end[1]
        assert hit == [0, 0]
        assert end[0] == pytest.approx(2 * math.sin(math.radians(degrees)), rel=5e-6)
        assert -start[0] * 1.5 == pytest.approx(end[0], rel=1e-5)
        assert [a.role for a in scene.angles] == ["result", "given"]


def test_impossible_transmission_has_no_ray() -> None:
    q = "Light goes from air (n=1) to glass (n=1.5). The transmitted angle is 60 degrees to the normal. Draw the ray."
    assert not problem_fences([], q, [], True)


@pytest.mark.parametrize(
    "subject", ["outgoing reflected ray", "reflected outgoing beam", "angle of reflection"]
)
def test_reflection_and_transmission_are_distinct_outgoing_paths(subject: str) -> None:
    q = (
        f"Light goes from glass (n=1.5) into air (n=1). The {subject} is at 60 degrees "
        "to the normal. Draw the ray."
    )
    (fence,) = problem_fences([], q, [], True)
    scene = SimulationBlockSpec.model_validate_json(fence.split("\n")[1])
    assert scene.optics and scene.optics.rays[0].points[-1][1] > 0
    assert [a.label for a in scene.angles] == ["60°", "60°"]
    assert [a.role for a in scene.angles] == ["result", "given"]
    assert not problem_fences([], q.replace(subject, "outgoing ray"), [], True)
