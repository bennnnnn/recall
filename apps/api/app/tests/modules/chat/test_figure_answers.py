"""The value a question asks for is written on its figure once the reply finds it."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.chat.figure_answers import with_found_values
from app.modules.chat.finalize.finalize_parts import label_found_values
from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES
from app.modules.math.figure.build import figure_fence
from app.modules.math.figure.request import FigureRequest
from app.tests.modules.chat.test_drawing_turn import _ctx, _state


def _m(what: str, value: float, name: str = "") -> dict[str, Any]:
    return {"what": what, "value": value, "name": name}


def _spec(fence: str) -> dict[str, Any]:
    spec: dict[str, Any] = json.loads(fence.split("\n", 1)[1].rsplit("```", 1)[0])
    return spec


def _drawn(question: str, reading: dict[str, Any]) -> str:
    fence = figure_fence(FigureRequest.model_validate(reading), [question])
    assert fence is not None
    return fence


def _labels(fence: str) -> set[str]:
    spec = _spec(fence)
    parts = [*spec.get("segments", []), *spec.get("angles", [])]
    return {part["label"] for part in parts if part.get("label")}


_LADDER = (
    "A ladder 10 ft long leans against a vertical wall so that the base of the ladder is "
    "6 ft from the wall. How high up the wall does the ladder reach?",
    {
        "kind": "polygon",
        "shape": "leaning",
        "unit": "ft",
        "measures": [_m("length", 10), _m("distance", 6)],
    },
)


@pytest.mark.parametrize(
    ("question", "reading", "reply", "added"),
    [
        (
            *_LADDER,
            "$$b = \\sqrt{64}$$\n$$b = 8\\ \\text{ft}$$\n\n```answer\nb = 8\\,\\mathrm{ft}\n```",
            {"b = 8 ft"},
        ),
        (*_LADDER, "The ladder reaches 8 feet up the wall.", {"8 ft"}),
        (*_LADDER, "$\\theta = \\cos^{-1}(0.6) \\approx 53.13^\\circ$", {"θ = 53.13°"}),
        (
            "The angles of a triangle are 50° and 60°. Find the third angle.",
            {
                "kind": "polygon",
                "shape": "triangle",
                "measures": [_m("angle", 50), _m("angle", 60)],
            },
            "$x = 180^\\circ - 110^\\circ = 70^\\circ$",
            {"x = 70°"},
        ),
        (
            "In a parallelogram one angle is 70°, its sides 5 cm and 8 cm. Find the others.",
            {
                "kind": "polygon",
                "shape": "parallelogram",
                "unit": "cm",
                "measures": [_m("side", 5), _m("side", 8), _m("angle", 70)],
            },
            "The others are 110°, 70° and 110°.",
            {"110°"},
        ),
        (
            "A right triangle has legs 3 and 4. Find the hypotenuse.",
            {
                "kind": "polygon",
                "shape": "right_triangle",
                "measures": [_m("leg", 3), _m("leg", 4)],
            },
            "$c^2 = 9 + 16 = 25$\n$c = \\sqrt{25} = 5$",
            {"c = 5"},
        ),
        (
            "From a point 50 m from the foot of a tower the angle of elevation of the top is "
            "40°. Find the height of the tower.",
            {
                "kind": "polygon",
                "shape": "elevation",
                "unit": "m",
                "measures": [_m("distance", 50), _m("angle", 40)],
            },
            "$h = 41.95498\\,\\mathrm{m}$\n\n```answer\nh = 41.95\\,\\mathrm{m}\n```",
            {"h = 41.95 m"},
        ),
        (
            "A rectangle is 5 cm by 4 cm. Find its diagonal.",
            {
                "kind": "polygon",
                "shape": "rectangle",
                "unit": "cm",
                "measures": [_m("length", 5), _m("width", 4)],
            },
            "$d = \\sqrt{41} \\approx 6.40\\text{ cm}$",
            {"d = 6.40 cm"},
        ),
        # The size left free by an area or a volume: drawn at the size the reply found.
        (
            "A rectangle is 8 cm long and has an area of 40 cm². Find its width.",
            {
                "kind": "polygon",
                "shape": "rectangle",
                "unit": "cm",
                "measures": [_m("length", 8)],
            },
            "$w = \\frac{40}{8} = 5\\text{ cm}$",
            {"w = 5 cm"},
        ),
        # A value that measures no part labels nothing.
        (
            "A rectangle is 8 cm long and has an area of 40 cm². Find its perimeter.",
            {
                "kind": "polygon",
                "shape": "rectangle",
                "unit": "cm",
                "measures": [_m("length", 8)],
            },
            "The area is 40 cm².\n\n```answer\nP = 26\\text{ cm}\n```",
            set(),
        ),
        (*_LADDER, "$h = 9\\text{ ft}$", set()),
        # Two results on one line of working each keep their own letter.
        *[
            (
                "A rectangle is 4 cm by 3 cm. Find its perimeter and its diagonal.",
                {
                    "kind": "polygon",
                    "shape": "rectangle",
                    "unit": "cm",
                    "measures": [_m("length", 4), _m("width", 3)],
                },
                f"$P = 14\\text{{ cm}}{between}d = 5\\text{{ cm}}$",
                {"d = 5 cm"},
            )
            for between in (" \\quad ", " \\qquad ", ", ", " \\Rightarrow ", " \\implies ")
        ],
    ],
)
def test_the_found_value_is_written_on_its_part(
    question: str, reading: dict[str, Any], reply: str, added: set[str]
) -> None:
    fence = _drawn(question, reading)
    assert _labels(with_found_values(fence, reply)) == _labels(fence) | added


def test_a_ladders_unasked_ground_angle_loses_its_empty_mark() -> None:
    spec = _spec(with_found_values(_drawn(*_LADDER), "$h = 8\\text{ ft}$"))
    assert all(angle.get("label") or angle.get("right") for angle in spec["angles"])


def _figure(shape: str, points: dict[str, tuple[float, float]], **parts: Any) -> str:
    spec = {
        "type": "figure",
        "shape": shape,
        "points": [{"name": n, "x": x, "y": y} for n, (x, y) in points.items()],
        **parts,
    }
    return f"```geometry\n{json.dumps(spec)}\n```"


def test_a_trapeziums_height_is_drawn_at_the_size_found() -> None:
    fence = _figure(
        "trapezium",
        {"A": (0, 0), "B": (10, 0), "C": (8, 5.5), "D": (2, 5.5)},
        segments=[
            {"a": "A", "b": "B", "label": "10 cm"},
            {"a": "B", "b": "C"},
            {"a": "C", "b": "D", "label": "6 cm"},
            {"a": "D", "b": "A"},
        ],
        faces=[["A", "B", "C", "D"]],
    )
    spec = _spec(with_found_values(fence, "Area 40 cm², so $h = 5\\text{ cm}$"))
    assert max(point["y"] for point in spec["points"]) == pytest.approx(5)
    assert spec["segments"][-1]["label"] == "h = 5 cm"


def test_a_letter_of_the_questions_keeps_its_name() -> None:
    fence = _figure(
        "right_triangle",
        {"A": (0, 0), "B": (3, 0), "C": (0, 4)},
        segments=[
            {"a": "A", "b": "B", "label": "3 cm"},
            {"a": "B", "b": "C", "label": "x"},
            {"a": "C", "b": "A", "label": "4 cm"},
        ],
    )
    assert "x = 5 cm" in _labels(with_found_values(fence, "$x = 5\\text{ cm}$"))
    assert "x" in _labels(with_found_values(fence, "$c = 5\\text{ cm}$"))


def test_the_distance_between_two_points_is_on_its_segment() -> None:
    spec = {
        "type": "points",
        "points": [{"x": 1, "y": 2, "label": "(1, 2)"}, {"x": 4, "y": 6, "label": "(4, 6)"}],
        "segments": [{"start": [1, 2], "end": [4, 6], "label": None}],
    }
    fence = f"```graph\n{json.dumps(spec)}\n```"
    found = _spec(with_found_values(fence, "$d = \\sqrt{25} = 5$\n\n```answer\n5\n```"))
    assert found["segments"][0]["label"] == "d = 5"


@pytest.mark.parametrize(
    "fence",
    [
        '```graph\n{"type":"function","expr":"x"}\n```',
        '```simulation\n{"type":"incline"}\n```',
        "```geometry\nnot json\n```",
    ],
)
def test_any_other_picture_is_left_alone(fence: str) -> None:
    assert with_found_values(fence, "$x = 5\\text{ cm}$") == fence


@pytest.mark.parametrize("degrees", [15, 60, 105, 120, 135, 150, 165])
def test_unit_circle_keeps_the_given_rotation_and_marks_the_worked_reference(degrees: int) -> None:
    fence = _drawn(
        f"Draw {degrees} degrees on a unit circle with the reference angle.",
        {"kind": "circle", "shape": "circle", "measures": [_m("angle", degrees)]},
    )
    labels = {f"{degrees}°"}
    assert _labels(fence) == labels
    assert _labels(with_found_values(fence, "The reference angle is 42°.")) == labels
    reference = min(degrees, 180 - degrees)
    worked = with_found_values(fence, f"The reference angle is {reference}°.")
    assert _labels(worked) == labels | {f"{reference}°"}
    assert len(_spec(worked)["angles"]) == (3 if degrees > 90 else 2)


def test_a_decimal_comma_keeps_the_questions_letter() -> None:
    fence = _figure(
        "right_triangle",
        {"A": (0, 0), "B": (3.3, 0), "C": (0, 4.4)},
        segments=[
            {"a": "A", "b": "B", "label": "3.3 cm"},
            {"a": "B", "b": "C", "label": "x"},
            {"a": "C", "b": "A", "label": "4.4 cm"},
        ],
    )
    for written in ("5.5", "5,5"):
        assert "x = 5.5 cm" in _labels(with_found_values(fence, f"$x = {written}\\text{{ cm}}$"))


def test_a_right_angle_that_would_not_survive_the_stretch_keeps_its_height() -> None:
    fence = _figure(
        "right_triangle",
        {"A": (0, 0), "B": (10, 0), "C": (3.6, 4.8), "D": (3.6, 0)},
        segments=[
            {"a": "A", "b": "B", "label": "10 cm"},
            {"a": "A", "b": "C"},
            {"a": "B", "b": "C"},
            {"a": "C", "b": "D", "dashed": True},
        ],
        angles=[
            {"at": "C", "a": "A", "b": "B", "right": True},
            {"at": "D", "a": "C", "b": "B", "right": True},
        ],
    )
    spec = _spec(with_found_values(fence, "The area is 20 cm², so $h = 4\\text{ cm}$"))
    at = {p["name"]: (p["x"], p["y"]) for p in spec["points"]}
    (cx, cy), (ax, ay), (bx, by) = at["C"], at["A"], at["B"]
    assert (ax - cx) * (bx - cx) + (ay - cy) * (by - cy) == pytest.approx(0)
    assert not any("h" in (s.get("label") or "") for s in spec["segments"])


def _plane(*segments: tuple[list[float], list[float]]) -> str:
    spec = {
        "type": "points",
        "points": [{"x": x, "y": y, "label": ""} for a, b in segments for x, y in (a, b)],
        "segments": [{"start": a, "end": b, "label": None} for a, b in segments],
    }
    return f"```graph\n{json.dumps(spec)}\n```"


@pytest.mark.parametrize(
    ("segments", "reply"),
    [
        # A midpoint's coordinates, each as long as a half by chance.
        (
            [([1, 2], [3, 2]), ([3, 2], [5, 2])],
            "$x_M = \\frac{1+5}{2} = 3$\n$y_M = \\frac{2+2}{2} = 2$",
        ),
        # An area and a gradient of the plotted shape.
        ([([0, 0], [4, 0]), ([0, 0], [0, 2])], "$A = \\frac{4 \\times 2}{2} = 4$"),
        ([([0, 0], [0, 2]), ([0, 2], [1, 4])], "$m = \\frac{4-2}{1-0} = 2$"),
    ],
)
def test_a_planes_coordinate_area_or_gradient_is_no_length(
    segments: list[tuple[list[float], list[float]]], reply: str
) -> None:
    fence = _plane(*segments)
    assert with_found_values(fence, reply) == fence


@pytest.mark.parametrize(
    "reply", ["$AB = 4$", "$d = 4$", "$d_{AB} = \\sqrt{16} = 4$", "The distance: $4$, $d = 4$"]
)
def test_a_planes_distance_is_written_however_it_is_named(reply: str) -> None:
    spec = _spec(with_found_values(_plane(([1, 2], [5, 2])), reply))
    assert spec["segments"][0]["label"].endswith("4")


def _rectangle(width: str, height: float = 4, side: str | None = None) -> str:
    """A rectangle ``width`` long, its other side free (4 high) unless ``side`` labels it."""
    long = float(width.split()[0])
    corners = {"A": (0.0, 0.0), "B": (long, 0.0), "C": (long, height), "D": (0.0, height)}
    return _figure(
        "rectangle",
        corners,
        segments=[
            {"a": "A", "b": "B", "label": width},
            {"a": "B", "b": "C", **({"label": side} if side else {})},
            {"a": "C", "b": "D"},
            {"a": "D", "b": "A"},
        ],
        faces=[["A", "B", "C", "D"]],
    )


def _height(fence: str) -> float:
    return float(max(point["y"] for point in _spec(fence)["points"]))


def test_a_side_found_equal_to_the_given_one_makes_a_square() -> None:
    said = "$8 \\times w = 64$\n\n$w = 8\\text{ cm}$"
    card = "\n\n```answer\nw = 8\\,\\mathrm{cm}\n```"
    assert _height(with_found_values(_rectangle("8 cm"), said + card)) == pytest.approx(8)
    # The given 8 beside a 64 of its own (8^2) is no answer: the side found is 6.
    other = "$8^2 = 64$\n\n$w = 6\\text{ cm}$\n\n```answer\nw = 6\\,\\mathrm{cm}\n```"
    assert _height(with_found_values(_rectangle("8 cm"), other)) == pytest.approx(4)


def _labelled(reply: str, *fences: str) -> str:
    return label_found_values(_state(_ctx("Find it.", figure_fences=list(fences)), reply))


def test_the_label_is_the_cards_value_after_every_correction() -> None:
    passes = [item.name for item in FINALIZE_PASSES]
    assert passes.index("figure_answers") > max(
        passes.index(name) for name in ("formal_answer", "pictures_by_part", "card_numbers")
    )
    fence = _rectangle("8 cm")
    card = "$8 w = 40$\n\n```answer\nw = 5\\,\\mathrm{cm}\n```"
    text = _labelled(f"{card}\n\n{fence}", fence)
    assert '"label":"w = 5 cm"' in text and "4 cm" not in text


def test_another_parts_answer_is_not_written_on_a_parts_picture() -> None:
    first, second = _rectangle("3 cm", 4, "4 cm"), _rectangle("8 cm")
    reply = (
        f"**(a) Perimeter**\n\n**Answer (a)**\n\n```answer\nP = 14 cm\n```\n\n{first}\n\n---\n\n"
        "**(b) Width**\n\n$5^2 = 25$, $r = 5\\text{ cm}$ and $8 w = 40$\n\n"
        f"**Answer (b)**\n\n```answer\nw = 5\\,\\mathrm{{cm}}\n```\n\n{second}\n"
    )
    text = _labelled(reply, first, second)
    assert first in text  # no diagonal of 5 cm from part (b)
    assert second not in text and '"label":"w = 5 cm"' in text
