"""A graph asked for alone is framed on what it shows, and said in a line from SymPy's values.

"Graph y = x^2 - 4x + 3" came back as a graph alone, sampled from -10 to 10: y ran to 143
and the roots and the vertex were squashed together (pre-launch test, 2026-12-01).
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.math.solve.graph_frame import framed_window, graph_caption, polynomial_graph
from app.modules.math.tools import _build_verified_block, extract_math_intent
from app.modules.math.tools import maybe_direct_math_reply as direct


def _reply(text: str) -> str:
    intent = extract_math_intent(text)
    assert intent is not None, f"no intent for {text!r}"
    reply = direct(_build_verified_block(intent, Settings(math_tools_enabled=True)), text)
    assert reply is not None
    return reply


def _graph(reply: str) -> dict[str, Any]:
    body = reply.split("```graph\n", 1)[1].split("\n```", 1)[0]
    return json.loads(body)


@pytest.mark.parametrize(
    ("expr", "window", "caption"),
    [
        (
            "x^2 - 4x + 3",
            (-2.0, 5.0),
            "The vertex of $y = x^{2} - 4 x + 3$ is at $(2, -1)$. It crosses the x-axis at "
            "$x = 1$ and $x = 3$, and the y-axis at $y = 3$.",
        ),
        (
            "x^2 + 1",
            (-3.0, 3.0),
            "The vertex of $y = x^{2} + 1$ is at $(0, 1)$. It never meets the x-axis, and "
            "crosses the y-axis at $y = 1$.",
        ),
        (
            "x^2 - 4x + 4",
            (-2.0, 4.0),
            "The vertex of $y = x^{2} - 4 x + 4$ is at $(2, 0)$. It touches the x-axis at "
            "$x = 2$, and the y-axis at $y = 4$.",
        ),
        (
            "x^3 - x",
            (-3.0, 3.0),
            "$y = x^{3} - x$ crosses the x-axis at $x = -1$, $x = 0$ and $x = 1$, and the "
            "y-axis at $y = 0$.",
        ),
        (
            "2x + 1",
            None,
            "$y = 2 x + 1$ has slope $2$. It crosses the x-axis at $x = - \\frac{1}{2}$, and "
            "the y-axis at $y = 1$.",
        ),
    ],
)
def test_a_polynomial_is_framed_and_said_from_its_own_values(
    expr: str, window: tuple[float, float] | None, caption: str
) -> None:
    graph = polynomial_graph(expr, "x")
    assert graph is not None
    assert framed_window(graph) == window
    assert graph_caption(graph) == caption


@pytest.mark.parametrize("expr", ["sin(x)", "1/x", "a*x^2 + 1", "5", "e^x"])
def test_no_polynomial_no_frame(expr: str) -> None:
    assert polynomial_graph(expr, "x") is None


def test_a_graph_alone_comes_with_its_line_and_its_frame() -> None:
    reply = _reply("Graph y = x^2 - 4x + 3")
    assert reply.startswith("The vertex of $y = x^{2} - 4 x + 3$ is at $(2, -1)$.")
    graph = _graph(reply)
    assert (graph["x_min"], graph["x_max"]) == (-2.0, 5.0)
    ys = [point[1] for point in graph["points"]]
    assert max(ys) <= 15 and min(ys) == pytest.approx(-1, abs=0.05)


def test_a_stated_window_is_kept_and_no_line_is_guessed_for_it() -> None:
    reply = _reply("plot y = x^3 - x from -2 to 2")
    assert reply.startswith("```graph")
    graph = _graph(reply)
    assert (graph["x_min"], graph["x_max"]) == (-2.0, 2.0)


def test_a_curve_that_is_no_polynomial_keeps_the_usual_window() -> None:
    reply = _reply("graph y = sin(x)")
    assert reply.startswith("```graph")
