"""The fallback follows each displacement in order and keeps signed coordinates."""

import json

import pytest

from app.core.config import Settings
from app.modules.physics.prompt import build_physics_augmentation
from app.modules.physics.scene_drawing.build import physics_fences
from app.modules.physics.scene_drawing.figure_read import problem_fences

_ROUTE = "A displacement is 6 m west then 8 m north. Find its magnitude and bearing. Draw the vectors and resultant."


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        (_ROUTE, [(-6, 0), (0, 8)]),
        (
            "A walker goes 4 km south, then 3 km west. Draw the resultant displacement.",
            [(0, -4000), (-3000, 0)],
        ),
        (
            "A drone flies 3 km north, 400 m east then 2 km south. Sketch its displacement vectors and resultant.",
            [(0, 3000), (400, 0), (0, -2000)],
        ),
    ],
)
def test_displacement_sequence(q: str, expected: list[tuple[int, int]]) -> None:
    (fence,) = problem_fences([], q, [], True)
    assert physics_fences([], [q]) == [fence]
    scene = json.loads(fence.splitlines()[1])
    assert scene["type"] == "vector_sum"
    *legs, total = scene["vectors"]
    x = y = 0
    for leg, (dx, dy) in zip(legs, expected, strict=True):
        assert leg["anchor"] == [x, y]
        assert (leg["dx"], leg["dy"]) == (dx, dy)
        x += dx
        y += dy
    assert (total["dx"], total["dy"]) == (x, y)
    assert total["role"] == "result"
    assert not problem_fences([], q, ["An earlier leg."], True)
    assert not problem_fences([], q, [], False)


@pytest.mark.parametrize(
    "legs",
    [
        "6 m west then 8 m",
        "6 m west or 8 m north",
        "6 m west and a second person walks 8 m north",
        "6 m west then 8 m north then returns to the start",
        "6 m west then 8 s north",
        "6 m west then 8 m north then 2 m west then 3 m south then 1 m east then 5 m north",
    ],
)
def test_incomplete_or_unrelated_journeys(legs: str) -> None:
    assert not problem_fences([], _ROUTE.replace("6 m west then 8 m north", legs), [], True)


@pytest.mark.parametrize(
    ("route", "label"),
    [
        ("6 m west then 8 m north", "36.87° W of N"),
        ("8 m north then 6 m west", "36.87° W of N"),
        ("6 m east then 8 m south", "36.87° E of S"),
        ("6 m west then 8 m south", "36.87° W of S"),
        ("6 m east then 8 m north", "36.87° E of N"),
    ],
)
def test_compass_resultant_names_its_reference_axis(route: str, label: str) -> None:
    (fence,) = problem_fences([], _ROUTE.replace("6 m west then 8 m north", route), [], True)
    scene = json.loads(fence.splitlines()[1])
    (angle,) = scene["angles"]
    assert angle["label"] == label
    assert angle["stage"] == scene["vectors"][-1]["stage"]


@pytest.mark.parametrize(
    ("route", "axis", "bearing"),
    [
        ("6 m west then 8 m north", "36.87° W of N", "323.13°"),
        ("6 m east then 8 m south", "36.87° E of S", "143.13°"),
        ("8 m south then 6 m west", "36.87° W of S", "216.87°"),
        ("6 m east then 8 m north", "36.87° E of N", "036.87°"),
    ],
)
async def test_bearing_context_matches_the_diagram(route: str, axis: str, bearing: str) -> None:
    q = _ROUTE.replace("6 m west then 8 m north", route)
    note, block, failed, impossible = await build_physics_augmentation(q, Settings())
    assert note and axis in note and bearing in note
    assert not failed and not impossible
    assert block and block.canonical_fence and not block.allow_direct
    assert not block.canonical_answer
    assert block.canonical_fence["type"] == "vector_sum"
    _, text_only, _, _ = await build_physics_augmentation(q.split("Draw")[0], Settings())
    assert text_only is None


@pytest.mark.parametrize(
    "request_text",
    [
        "the displacement of the fourth leg",
        "the resultant displacement with a further rotation of 15°",
    ],
)
def test_different_requested_vector(request_text: str) -> None:
    q = f"A walker goes 6 m west then 8 m north then 2 m east. Find {request_text}. Draw the vectors."
    assert not problem_fences([], q, [], True)


@pytest.mark.parametrize(
    ("heading", "east"),
    [("30° west of north", -3), ("on a bearing of 030°", 3)],
)
def test_heading_owns_its_angle(heading: str, east: int) -> None:
    q = f"A displacement is 6 m {heading} then 8 m east. Find its magnitude and bearing. Draw the vectors."
    (fence,) = problem_fences([], q, [], True)
    scene = json.loads(fence.splitlines()[1])
    first, _, result = scene["vectors"]
    assert first["dx"] == pytest.approx(east)
    assert result["dx"] == pytest.approx(8 + east)
    assert result["dy"] == pytest.approx(27**0.5, abs=0.001)


@pytest.mark.parametrize(
    "target",
    [
        "the bearing of the displacement needed to get back to the starting point",
        "the displacement from the finish to the origin",
        "the displacement needed to close the triangle",
    ],
)
def test_return_vector_closes_both_drawing_paths(target: str) -> None:
    q = f"A walker goes 6 m west then 8 m north then 2 m east. Find {target}. Draw the vectors."
    description = json.dumps(
        {
            "kind": "vectors",
            "layout": "chain",
            "quantity": "displacement",
            "arrows": [
                {"size": "6 m", "direction": "west"},
                {"size": "8 m", "direction": "north"},
                {"size": "2 m", "direction": "east"},
            ],
            "resultant": True,
        }
    )
    (fence,) = problem_fences([], q, [], True)
    assert problem_fences([description], q, [], True) == [fence]
    scene = json.loads(fence.splitlines()[1])
    first, _, last, result = scene["vectors"]
    assert first["anchor"] == [4, -8]
    assert last["anchor"] == [-2, 0]
    assert result["anchor"] == [0, 0]
    assert [result["dx"], result["dy"]] == first["anchor"]
    assert scene["angles"][0]["label"] == "26.57° E of S"


def test_requested_leg_has_no_net_arrow() -> None:
    q = "A walker goes 6 m west then 8 m north then 2 m east. Find the displacement of the last leg. Draw the vectors."
    (fence,) = problem_fences([], q, [], True)
    scene = json.loads(fence.splitlines()[1])
    assert len(scene["vectors"]) == 3
    assert scene["vectors"][-1]["dx"] == 2


def test_leading_ask_is_not_lost_to_a_later_draw_request() -> None:
    q = "Find the bearing of the last displacement: a walker goes 6 m west then 8 m north then 2 m east. Draw the vectors."
    (fallback,) = problem_fences([], q, [], True)
    description = json.dumps(
        {
            "kind": "vectors",
            "layout": "chain",
            "quantity": "displacement",
            "arrows": [
                {"size": "6 m", "direction": "west"},
                {"size": "8 m", "direction": "north"},
                {"size": "2 m", "direction": "east"},
            ],
            "resultant": True,
        }
    )
    (drawing,) = problem_fences([description], q, [], True)
    assert fallback == drawing
    assert all(v["role"] != "result" for v in json.loads(drawing.splitlines()[1])["vectors"])


async def test_mixed_headings_still_use_the_compass_reference() -> None:
    q = "A displacement is 6 m at 30° above the horizontal then 8 m north. Find its magnitude and bearing. Draw the vectors."
    (drawing,) = problem_fences([], q, [], True)
    angle = json.loads(drawing.splitlines()[1])["angles"][0]
    assert angle["label"] == "25.28° E of N"
    note, _, _, _ = await build_physics_augmentation(q, Settings())
    assert note and "25.28° E of N" in note and "025.28°" in note


@pytest.mark.parametrize(
    ("which", "expected"),
    [("first", "270.00°"), ("second", "000.00°"), ("3rd", "090.00°"), ("last", "090.00°")],
)
@pytest.mark.parametrize("before", [True, False])
async def test_bearing_of_a_leg(which: str, expected: str, before: bool) -> None:
    ask = f"Find the bearing of the {which} displacement"
    setup = "A walker goes 6 m west then 8 m north then 2 m east"
    q = (f"{ask}: {setup}" if before else f"{setup}. {ask}") + ". Draw the vectors."
    note, _, _, _ = await build_physics_augmentation(q, Settings())
    assert note and expected in note and "333.43°" not in note


def _labels(question: str, *sizes: str, resultant: bool) -> list[str]:
    headings = {"6 m": "west", "8 m": "north", "2 m": "east"}
    description = json.dumps(
        {
            "kind": "vectors",
            "layout": "chain",
            "quantity": "displacement",
            "arrows": [{"size": size, "direction": headings[size]} for size in sizes],
            "resultant": resultant,
        }
    )
    (fence,) = problem_fences([description], question, [], True)
    return [v["label"] for v in json.loads(fence.splitlines()[1])["vectors"]]


def test_a_leg_and_the_resultant_asked_together_keep_the_resultant() -> None:
    q = (
        "A walker goes 6 m west then 8 m north then 2 m east. Find the displacement of the last "
        "leg and the resultant displacement. Draw the vectors and resultant."
    )
    assert _labels(q, "6 m", "8 m", "2 m", resultant=True)[-1] == "R = 8.94 m"


def test_an_unread_connecting_verb_keeps_the_described_legs() -> None:
    q = (
        "A walker goes 6 m west then walks 8 m north. Find the bearing of the last "
        "displacement. Draw the vectors."
    )
    for resultant in (False, True):
        assert _labels(q, "6 m", "8 m", resultant=resultant) == ["6 m", "8 m"]


def test_a_leading_ask_may_name_the_walker() -> None:
    q = "Find the {} displacement of a walker who goes 6 m west then 8 m north. Draw the vectors."
    assert _labels(q.format("resultant"), "6 m", "8 m", resultant=True)[-1] == "R = 10 m"
    assert _labels(q.format("last"), "6 m", "8 m", resultant=True) == ["6 m", "8 m"]


async def test_the_journey_picture_is_no_checked_answer() -> None:
    q = "A displacement is 6 m west then 8 m north. Find its magnitude and bearing. Draw the vectors."
    _, block, _, _ = await build_physics_augmentation(q, Settings())
    assert block and block.picture_only and block.canonical_fence
