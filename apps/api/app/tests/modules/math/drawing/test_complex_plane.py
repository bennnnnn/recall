"""Complex-plane pictures are anchored to the current request, including every root."""

import math

import pytest

from app.modules.math.drawing.build import drawn_fences
from app.modules.math.schemas.plot import PlotGraphSpec


def graph(question: str, bodies: list[str]) -> PlotGraphSpec:
    (fence,) = drawn_fences(bodies, [question], "Try plotting 8 + 7i instead.")
    assert fence.startswith("```graph\n")
    plot = PlotGraphSpec.model_validate_json(fence.splitlines()[1])
    assert plot.equal and (plot.x_label, plot.y_label) == ("Re", "Im")
    assert plot.x_min == plot.y_min == -plot.x_max == -plot.y_max
    for point, ray in zip(plot.points, plot.curves[0].segments, strict=True):
        assert plot.x_min < point.x < plot.x_max and plot.y_min < point.y < plot.y_max
        assert ray == [(0, 0), (point.x, point.y)]
    return plot


@pytest.mark.parametrize(
    ("expression", "value", "angle"),
    [
        ("z = −3 + 3i", -3 + 3j, 135),
        ("-i", -1j, -90),
        ("i", 1j, 90),
        ("1 - i", 1 - 1j, -45),
        ("-2-0i", -2, 180),
        ("2.5", 2.5, 0),
        ("-0.4-.4i", -0.4 - 0.4j, -135),
        (r"$-3+3\mathrm{i}$", -3 + 3j, 135),
    ],
)
def test_principal_argument(expression: str, value: complex, angle: int) -> None:
    plot = graph(
        f"Plot {expression} on the complex plane. Label its modulus and principal argument.", []
    )
    (point,) = plot.points
    assert complex(point.x, point.y) == pytest.approx(value)
    assert f"{abs(value):.5g}" in plot.curves[0].label
    assert f"{angle}°" in plot.curves[-1].label
    if angle:
        (arc,) = plot.curves[1].segments
        assert arc[0][1] == 0
        assert math.degrees(math.atan2(arc[-1][1], arc[-1][0])) == pytest.approx(angle)


@pytest.mark.parametrize(
    ("question", "n", "target"),
    [
        (
            "Find all three cube roots of 8. Plot them in the complex plane and explain why they are equally spaced.",
            3,
            8,
        ),
        ("Plot $z^{3} = -i$ on an Argand diagram", 3, -1j),
        (r"Plot $z^{3}=-\mathrm{i}$ on an Argand diagram", 3, -1j),
        ("Plot z¹² = 1 on the complex plane", 12, 1),
        ("Draw z³ = -i on an Argand diagram", 3, -1j),
        ("Plot z^5 = -1 + 2i in the complex plane", 5, -1 + 2j),
        ("Plot the 12th roots of 1 in the complex plane", 12, 1),
        ("Plot all the cube roots of 8 in the complex plane", 3, 8),
        ("Graph square roots of -4 on the Argand plane", 2, -4),
    ],
)
def test_root_orbit(question: str, n: int, target: complex) -> None:
    plot = graph(question, ['{"points":[[1,2]]}'])
    values = [complex(p.x, p.y) for p in plot.points]
    assert len(values) == n
    for k, v in enumerate(values):
        assert v**n == pytest.approx(target)
        assert abs(v - values[k - 1]) == pytest.approx(2 * abs(v) * math.sin(math.pi / n))
    (ring,) = plot.curves[1].segments
    assert ring[0] == pytest.approx(ring[-1])
    assert all(abs(complex(*xy)) == pytest.approx(abs(values[0])) for xy in ring)


@pytest.mark.parametrize(
    "object_text",
    [
        "0",
        "2 3i",
        "z*z=2",
        "3+i and 4-i",
        "3i+4",
        "z^0=1",
        "z^13=1",
        "two cube roots of 8",
        "1+2i divided by i",
        "9" * 400,
        "9" * 990,
    ],
)
def test_no_partial_or_stale_picture(object_text: str) -> None:
    old = "Plot 2+i on the complex plane."
    for question in (
        f"Plot {object_text} on the complex plane.",
        "Solve z^3=1 in the complex plane.",
        old + " Show its inverse.",
        "What is the current I?",
    ):
        assert drawn_fences([], [question, old], "") == []


def test_crowded_roots_are_labelled_by_their_argument() -> None:
    """Four pairs of coordinates overlapped on a phone's chart."""
    plot = graph("Plot z^4=-1 on an Argand diagram", [])
    assert [p.label for p in plot.points] == ["45°", "135°", "-135°", "-45°"]
    three = graph("Plot the cube roots of 8 on an Argand diagram", [])
    assert three.points[0].label == "(2, 0)"
