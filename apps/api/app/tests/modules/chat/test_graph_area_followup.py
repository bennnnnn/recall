"""A graph of an earlier area shades that area (live, 2026-12-08).

"random math q: whats the area under y = 3x^2 from 0 to 2" was worked to 8; "graph it" then
drew y = 3x² on [-3, 3] with nothing shaded. The drawing of an earlier definite integral or
area between bounds now shades the area the server read in that problem, framed around it.
Through the turn's own seams: the follow-up a model's read of "it" resolves
(``resolve_subject_followup``), the subject fetch (``fetch_subject``) and the direct reply.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.modules.chat.prompt.prompt_builder import fetch_subject
from app.modules.chat.turn_prep.followups import resolve_subject_followup
from app.modules.math.fence import validate_math_fences_worker
from app.modules.math.tools.direct import maybe_direct_math_reply
from app.services.solving import VerifiedMathBlock

_SETTINGS = Settings(math_tools_enabled=True, web_search_enabled=False)
_AREA = "random math q: whats the area under y = 3x^2 from 0 to 2"
# A model's own curve of the graph, as the live reply wrote it.
_MODEL_CURVE = '{"type":"function","expr":"3x^2","x_min":-3.0,"x_max":3.0,"points":[[0,0],[1,3]]}'
_AREA_REPLY = "## Area\n\n$$\\int_0^2 3x^2\\,dx = 8$$\n\n```answer\n8\n```"


async def _drawn(
    problem: str, line: str, *, read: bool, asked: bool = False
) -> VerifiedMathBlock | None:
    """The verified block of ``line`` after ``problem``: with a model's read of "it" naming
    ``problem`` (the follow-up's rewrite, that one line), or with none (the line itself,
    the chat's earlier lines). ``asked``: the turn's read says the line asks to see it."""
    messages = [
        {"role": "user", "content": problem},
        {"role": "assistant", "content": _AREA_REPLY},
        {"role": "user", "content": line},
    ]
    referent = problem if read else None
    followup = resolve_subject_followup(line, messages, referent=referent, asked=asked)
    fetched = await fetch_subject(
        line,
        _SETTINGS,
        prior_user_messages=[problem],
        math_followup_problem=followup.math,
    )
    verified = fetched.verified
    assert verified is None or isinstance(verified, VerifiedMathBlock)
    return verified


def _graph(verified: VerifiedMathBlock | None) -> dict[str, object]:
    assert verified is not None and verified.canonical_fence is not None
    return verified.canonical_fence


def _region_xs(graph: dict[str, object]) -> list[float]:
    """The x of every corner of the graph's one shaded region."""
    regions = graph["regions"]
    assert isinstance(regions, list) and len(regions) == 1
    return [float(x) for x, _y in regions[0]["points"]]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "line, read, asked",
    [
        ("graph it", True, False),
        ("draw it", True, False),
        ("can I see it?", True, False),
        # "show me the graph" asks to see it by the turn's read, not by its words. (A bare
        # "show me" after a solve is its working, as before.)
        ("show me the graph", True, True),
        # No read of "it" (off, failed, late): the line draws the last plottable line.
        ("graph it", False, False),
    ],
)
async def test_graph_of_an_earlier_area_shades_it(
    thread_sympy_executor: None, line: str, read: bool, asked: bool
) -> None:
    verified = await _drawn(_AREA, line, read=read, asked=asked)
    graph = _graph(verified)
    assert graph["type"] == "plot"
    xs = _region_xs(graph)
    assert min(xs) == pytest.approx(0) and max(xs) == pytest.approx(2)
    # The window holds the area with a margin, not the default [-3, 3].
    assert -1 < float(graph["x_min"]) < 0 and 2 < float(graph["x_max"]) < 3  # type: ignore[arg-type]
    curves = graph["curves"]
    assert isinstance(curves, list) and [curve["label"] for curve in curves] == ["y = 3x²"]
    reply = maybe_direct_math_reply(verified, line)
    if asked:
        # Words that do not say "it" are the model's to answer, as a plain curve was: the
        # reply's own curve gives way to the shaded plot (the maths fence pass).
        assert reply is None
        model_reply = "Here it is.\n\n```graph\n" + _MODEL_CURVE + "\n```\n"
        reply = validate_math_fences_worker(model_reply, verified)
        assert _MODEL_CURVE not in reply
    assert reply is not None and '"type":"plot"' in reply
    caption = "area between $y = 3 x^{2}$ and the x-axis from $x = 0$ to $x = 2$"
    assert verified is not None and caption in (verified.graph_caption or "")
    assert asked or caption in reply


@pytest.mark.asyncio
async def test_area_between_lines_written_first_is_read_and_shaded(
    thread_sympy_executor: None,
) -> None:
    problem = "area between x=1 and x=4 under y = x^2 + 1"
    asked = await fetch_subject(problem, _SETTINGS)
    assert asked.verified is not None and "24" in (asked.verified.canonical_answer or "")
    verified = await _drawn(problem, "draw it", read=True)
    graph = _graph(verified)
    assert graph["type"] == "plot"
    xs = _region_xs(graph)
    assert min(xs) == pytest.approx(1) and max(xs) == pytest.approx(4)
    assert float(graph["x_min"]) < 1 and float(graph["x_max"]) > 4  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_graph_with_no_earlier_integral_is_unchanged(thread_sympy_executor: None) -> None:
    fetched = await fetch_subject("graph y = 3x^2", _SETTINGS)
    graph = _graph(fetched.verified)  # type: ignore[arg-type]
    assert graph["type"] == "function"
    assert "regions" not in graph


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [True, False])
async def test_graph_after_an_indefinite_integral_shades_nothing(
    thread_sympy_executor: None, read: bool
) -> None:
    graph = _graph(await _drawn("integrate 3x^2", "graph it", read=read))
    assert graph["type"] == "function"
    assert graph["expr"] in {"3x^2", "3*x**2"}


@pytest.mark.asyncio
async def test_a_different_function_after_an_integral_shades_nothing(
    thread_sympy_executor: None,
) -> None:
    """A typed graph of its own, even right after the integral, draws only its curve."""
    for line in ("graph y = sin(x)", "graph y = 3x^2"):
        fetched = await fetch_subject(line, _SETTINGS, prior_user_messages=[_AREA])
        graph = _graph(fetched.verified)  # type: ignore[arg-type]
        assert graph["type"] == "function", line
        assert "regions" not in graph


@pytest.mark.asyncio
async def test_graph_of_an_area_between_curves_draws_both_and_shades_between(
    thread_sympy_executor: None,
) -> None:
    graph = _graph(await _drawn("find the area between y = x^2 and y = x", "graph it", read=True))
    assert graph["type"] == "plot"
    curves = graph["curves"]
    assert isinstance(curves, list) and len(curves) == 2
    xs = _region_xs(graph)
    assert min(xs) == pytest.approx(0) and max(xs) == pytest.approx(1)


@pytest.mark.parametrize("given", ["2x", "2x + 3", "x"])
def test_a_scalar_change_must_not_remove_a_variable(given: str) -> None:
    from app.services.subjects.registry import subject_adapter

    change = subject_adapter("math").followups.changed_problem
    assert change("Graph y = 2x + 3", [(given, "-1")]) is None
    assert change("Graph y = 12x + 3", [("2", "6")]) is None
    assert change("Graph y = 2x + 3", [(given, ".5")]) is None


def test_a_decimal_written_without_its_zero_is_a_scalar() -> None:
    from app.services.subjects.registry import subject_adapter

    change = subject_adapter("math").followups.changed_problem
    assert change("Graph y = .5x + 3", [(".5", "-1")]) == "Graph y = -1x + 3"
    assert change("Graph y = 2x + 3", [("2", ".5")]) == "Graph y = .5x + 3"


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", ["", " Teach me what the slope means."])
async def test_the_changed_coefficient_keeps_the_rest_of_the_function(
    extra: str, thread_sympy_executor: None
) -> None:
    from app.core.readings import read_off_loop
    from app.modules.chat.turn_prep.followups import resolve_posed_followup

    line = "Keep the intercept and change the slope to -1. Draw it again."
    follow = await read_off_loop(
        resolve_posed_followup,
        line,
        "Graph y = 2x + 3." + extra,
        "Here is the line.",
        [("2", "-1")],
        timeout=5,
    )
    assert follow and follow.math
    fetched = await fetch_subject(line, _SETTINGS, math_followup_problem=follow.math)
    assert isinstance(fetched.verified, VerifiedMathBlock)
    points = _graph(fetched.verified)["points"]
    assert isinstance(points, list) and len(points) > 1
    assert all(y == pytest.approx(3 - x, abs=0.001) for x, y in points)
