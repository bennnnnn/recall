"""A graph request consumes all comparisons and stays with its solution."""

import json

import pytest

from app.core.config import Settings
from app.core.readings import begin_turn, read_off_loop
from app.modules.chat.asks_turn import write_the_rest
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.math.match.inequality_plot import number_line_request, region_request
from app.modules.math.solve.half_planes import intersection_plot
from app.modules.math.tools.prompt import build_math_augmentation
from app.services.text.md_fence_scan import iter_closed_fences
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case, saved_reply
from app.tests.modules.chat.test_asks_turn import _read
from app.tests.modules.chat.test_drawing_turn import _ctx, _settings


@pytest.mark.parametrize(
    ("question", "answer", "intervals"),
    [
        (r"Solve $2x+3\leq 7$ and show it on a number line", r"x \le 2", 1),
        (r"Solve $2x+3\geq 7$ and graph it", r"x \ge 2", 1),
        (r"Solve $|2x-1|\leq 5$ and graph it.", r"-2 \le x \le 3", 1),
        ("2x+3<7 and show it on a number line", "x < 2", 1),
        ("Solve 2×x+3<7 and show it on a number line", "x < 2", 1),
        (r"Solve \(2x+3\leq 7\) and show it on a number line", r"x \le 2", 1),
        ("Can you solve 2x+3<7 and show it on a number line?", "x < 2", 1),
        ("Could you please solve 2x+3<7 and graph the solution", "x < 2", 1),
        (r"Solve $2\theta +3<7$ and show it on a number line", r"\theta < 2", 1),
        ("Solve $2x+3<7$ and show it on a number line", "x < 2", 1),
        (r"Solve \(2x+3<7\) and graph it.", "x < 2", 1),
        ("Solve -3x+7 ≤ 16 and graph the solution on a number line.", r"x \ge -3", 1),
        ("Solve and graph -5 < 2x + 1 ≤ 9.", r"-3 < x \le 4", 1),
        ("Solve |2x-1| ≤ 5 and graph it.", r"-2 \le x \le 3", 1),
        ("Solve and graph |3x+1| > 7.", r"x > 2", 2),
        ("Solve x^2-5x+6>0 and show the solution on a number line.", r"x < 2", 2),
        # The keypad's power key writes braces and its strict comparator no command.
        ("Solve $x^{2}-5x+6>0$ and show it on a number line", r"x < 2", 2),
        ("Solve 2x<sqrt(2) and show it on a number line", r"\frac{\sqrt{2}}{2}", 1),
        ("Solve 2x<pi and show it on a number line", r"\frac{\pi}{2}", 1),
    ],
)
async def test_single_inequality(question: str, answer: str, intervals: int) -> None:
    assert plan_turn(question).texts() == (question,)
    route = await route_case(Case("inequality", "math", question, Expect(), ""))
    assert route.instant_text
    saved = await saved_reply(route)
    for reply in (route.instant_text, saved):
        [(start, end, card)] = iter_closed_fences(reply, "answer")
        assert answer in card
        assert "**1. " in reply[:start]
        [(graph, _, body)] = iter_closed_fences(reply, "graph")
        assert graph >= end
        spec = json.loads(body)
        assert spec["type"] == "number_line"
        assert len(spec["intervals"]) == intervals
        if reply == saved:
            assert "verified: true" in card


async def test_a_pasted_power_is_drawn() -> None:
    question = "Solve x⁴<16 and show it on a number line"
    reply = (await route_case(Case("inequality", "math", question, Expect(), ""))).instant_text
    assert reply and "-2 < x < 2" in reply
    [(_, _, body)] = iter_closed_fences(reply, "graph")
    assert json.loads(body)["type"] == "number_line"


def test_the_sign_for_pi_is_part_of_the_inequality() -> None:
    assert number_line_request("Solve 2x<π and graph it") == "2x<π"


async def test_region_uses_both_lines_and_clips_only_the_common_side() -> None:
    question = "Graph y > 2x - 1 and y ≤ -x + 5. Shade the overlap."
    _, block = await build_math_augmentation(question, Settings(math_tools_enabled=True))
    assert block and isinstance(block.canonical_fence, dict)
    plot = block.canonical_fence
    assert plot["type"] == "plot"
    assert plot["lines"][0]["role"] == "segment"
    assert plot["lines"][0]["label"] == "y > 2x - 1"
    assert plot["curves"][0]["label"] == "y ≤ -x + 5"
    polygon = plot["regions"][0]["points"]
    assert (2, 3) in map(tuple, polygon)
    assert all(2 * x - 1 <= y <= -x + 5 for x, y in polygon)


def test_bounded_region_parallel_edges_and_strict_sides() -> None:
    triangle = intersection_plot(["x>=0", "y>=0", "x+y<=6"])
    assert triangle and set(triangle.regions[0].points) == {(0, 0), (0, 6), (6, 0)}
    strip = intersection_plot(["x+y<6", "x+y>2"])
    assert strip and not strip.curves and len(strip.lines) == 2
    assert all(2 <= x + y <= 6 for x, y in strip.regions[0].points)
    for lower in ("y > x/3", "0.3y > 0.1x"):
        scaled = intersection_plot([lower, "3y <= x+6"])
        assert scaled and scaled.regions
        assert {round(3 * y - x, 8) for x, y in scaled.regions[0].points} == {0, 6}
    assert not intersection_plot(["x+y<1", "x+y>=2"])
    assert not intersection_plot(["y>x", "y<=x"])
    assert not intersection_plot(["x/x+y>2", "x+y<=4"])
    assert not intersection_plot(["y>x^2", "y<4"])


@pytest.mark.parametrize(
    "text",
    [
        "Solve x > 4 and graph x^2.",
        "Explain x > 4 and graph it.",
        "Other(x) < 7 and graph it.",
        "Solve x < 3 and graph it over the integers.",
        "Graph y>x or y<-x.",
        "Graph x+y<4 and x+y>2. Find the area.",
        "Solve and graph x<2 and compute 3+4.",
        "Solve 2x<cost and show it on a number line",
    ],
)
def test_extra_questions_are_not_presentation(text: str) -> None:
    assert not number_line_request(text)
    assert not region_request(text)


async def test_graph_and_interval_survive_a_two_result_read() -> None:
    from app.services.subjects.dispatch import read_direct_reply

    begin_turn()
    question = "Solve and graph -5 < 2x + 1 ≤ 9."
    settings = _settings(math_tools_enabled=True)
    plan = await read_off_loop(plan_turn, question, timeout=5)
    assert plan and not plan.multi
    _, block = await build_math_augmentation(question, settings)
    assert block
    reply = await read_direct_reply(block, question, settings)
    assert reply and "number_line" in reply
    read = _read(2)
    await read
    ctx = _ctx(question, instant_reply=reply, verified_subject=block, live_read=read)
    await write_the_rest(ctx, settings)
    assert ctx.instant_reply == reply and ctx.verified_subject == block
