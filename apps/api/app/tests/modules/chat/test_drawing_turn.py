"""The picture a maths reply describes: asked for, kept off the phone, checked, drawn.

Round 3 (2026-11-14) left 32 of 61 pictures undrawn: the server drew only what its figure
read could name, and the reply model was told never to draw. Now, on a maths turn asking
to see a picture, the reply describes it in a ```draw block; the block never streams to
the phone; finalize checks it against the question and draws it under the reply, in place
of the figure read's picture and of any sketch or Mermaid diagram the reply drew for it.
A block on a turn not asked for one, or one that does not check, goes with no note.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.orm import User
from app.modules.chat import drawing_turn, figure_turn
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.draw_stream import DrawScan, without_draw_blocks
from app.modules.chat.drawing_turn import (
    ReplyDrawing,
    ask_for_a_drawing,
    attach_drawing,
    write_for_a_picture,
)
from app.modules.chat.finalize.finalize_passes import FinalizeState
from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.chat.worked.worked_stream import ReplyFilter
from app.modules.math.drawing.contract import DRAW_CONTRACT
from app.modules.physics.scene_drawing.contract import MOTION_DRAW_CONTRACT
from app.services.text.md_fence_scan import iter_closed_fences, iter_fences
from app.tests.modules.chat.chat_test_support import turn_deps

if TYPE_CHECKING:
    from redis.asyncio import Redis

_VECTORS = (
    "Find the angle between the vectors (-1, 1, 1) and (2, 2, 2), and draw both from the origin."
)
_DESCRIPTION = json.dumps(
    {
        "kind": "space",
        "items": [
            {"item": "axes"},
            {"item": "vector", "name": "u", "to": [-1, 1, 1]},
            {"item": "vector", "name": "v", "to": [2, 2, 2]},
        ],
    }
)
_REPLY = f"Let $u$ and $v$ be the vectors.\n\n**Answer** $\\theta \\approx 70.53^\\circ$\n\n```draw\n{_DESCRIPTION}\n```\n"


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def _ctx(line: str = _VECTORS, **fields: Any) -> StreamContext:
    user = User(id=uuid4(), name="Bini", plan="pro", emoji_use="some", locale="en")
    ctx = StreamContext(
        user_id=user.id,
        chat_id=uuid4(),
        model="smart-chat",
        prompt_messages=[{"role": "system", "content": "rules"}, {"role": "user", "content": line}],
        run_title=False,
        user_message_content=line,
        reserved_tokens=0,
        max_output_tokens=0,
        user_timezone="UTC",
        user=user,
    )
    for name, value in fields.items():
        setattr(ctx, name, value)
    return ctx


def _decision(**fields: Any) -> TurnDecision:
    return TurnDecision(live=False, think=False, **fields)


def _read(**fields: Any) -> asyncio.Future[TurnDecision | None]:
    read: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    read.set_result(_decision(**fields))
    return read


def _deadline(seconds: float = 1.2) -> float:
    return asyncio.get_running_loop().time() + seconds


def _state(ctx: StreamContext, text: str, *, cancelled: bool = False) -> FinalizeState:
    return FinalizeState(
        deps=turn_deps(),
        settings=_settings(),
        ctx=ctx,
        raw=text,
        text=text,
        usage={},
        outcome=TurnOutcome(),
        was_cancelled=cancelled,
        should_cancel=None,
    )


@pytest.mark.parametrize(
    ("subject", "picture", "asked"),
    [
        ("maths", "diagram", True),
        # The contract draws graphs too (kind "plot").
        ("maths", "graph", True),
        ("maths", "none", False),
        # A physics graph (F against x, v against t) is drawn as any curve is (u5-087), and
        # only when the read asks for one; a physics diagram is physics' own contract
        # (``test_drawing_turn_physics``); a photo is never drawn.
        ("physics", "graph", True),
        ("physics", "none", False),
        ("physics", "photo", False),
        ("chemistry", "graph", False),
        ("everyday", "diagram", False),
        ("maths", "image", False),
    ],
)
async def test_ask_for_a_drawing_follows_the_read(subject: str, picture: str, asked: bool) -> None:
    ctx = _ctx()
    await ask_for_a_drawing(
        ctx, _settings(), _decision(subject=subject, picture=picture), _deadline()
    )
    assert (ctx.drawing is not None) == asked
    assert any(m["content"].startswith(DRAW_CONTRACT) for m in ctx.prompt_messages) == asked
    if asked:
        assert ctx.drawing is not None and ctx.drawing.asked == "read"
        # Beside the message, before it; a physics graph with physics' motion in stages too
        # (Grade 8 round, t15: a bicycle ride in four stages).
        contract = ctx.prompt_messages[-2]["content"]
        assert contract.startswith(DRAW_CONTRACT)
        assert (MOTION_DRAW_CONTRACT in contract) == (subject == "physics")


@pytest.mark.parametrize(
    ("line", "maths", "asked"),
    [
        ("Draw the cone of radius 3 cm and find its volume.", True, True),
        ("Sketch the vectors a = (1, 2, 3) and b = (0, 1, 1).", True, True),
        ("Show that the volume of the frustum is (π/3)h(R² + rR + r²).", True, False),
        ("Find the volume of a cone of radius 3 cm and height 4 cm.", True, False),
        ("Draw me a cat wearing a hat.", False, False),
    ],
)
async def test_ask_for_a_drawing_without_a_read_asks_a_maths_message_in_words(
    monkeypatch: pytest.MonkeyPatch, line: str, maths: bool, asked: bool
) -> None:
    monkeypatch.setattr(drawing_turn, "_a_maths_turn", lambda _ctx: maths)
    ctx = _ctx(line)
    await ask_for_a_drawing(ctx, _settings(), None, _deadline())
    assert (ctx.drawing is not None and ctx.drawing.asked == "words") == asked


async def test_ask_for_a_drawing_is_off_with_its_switch_or_an_instant_reply() -> None:
    read = _decision(subject="maths", picture="diagram")
    off = _ctx()
    await ask_for_a_drawing(off, _settings(draw_descriptions_enabled=False), read, _deadline())
    instant = _ctx(instant_reply="It is 3 pm.")
    await ask_for_a_drawing(instant, _settings(), read, _deadline())
    assert off.drawing is None and instant.drawing is None


_SKETCH = "Find the local maximum of f(x) = x/(1 + x)², and sketch its graph."


@pytest.mark.parametrize(
    ("line", "picture", "verified", "kept"),
    [
        # Round 3's c031: the solver's card alone answered, and no graph could be described.
        (_SKETCH, "graph", True, False),
        # The read says no picture: the instant reply stands.
        (_SKETCH, None, True, True),
        # A server reply with no solve behind it (the time, a setting) is no maths card.
        (_SKETCH, "graph", False, True),
        # Nothing asked to be seen: no wait, the instant reply stands.
        ("Find the local maximum of f(x) = x/(1 + x)².", "graph", True, True),
    ],
)
async def test_a_picture_asked_for_takes_the_place_of_an_instant_card(
    line: str, picture: str | None, verified: bool, kept: bool
) -> None:
    from app.services.solving import VerifiedMathBlock

    solved = VerifiedMathBlock(text="1/4") if verified else None
    read = _read(subject="maths", picture=picture) if picture else _read(subject="maths")
    ctx = _ctx(line, instant_reply="The maximum is 1/4.", verified_subject=solved, live_read=read)
    await drawing_turn.write_for_a_picture(ctx, _settings())
    assert (ctx.instant_reply is not None) == kept


async def _late(decision: TurnDecision, after: float) -> TurnDecision | None:
    await asyncio.sleep(after)
    return decision


@pytest.mark.parametrize(
    ("line", "after", "asked"),
    [
        # Round 3's c082: the reply's call went out before the read; it says draw.
        ("Find the angle between (−1, 1, 1) and (2, 2, 2), and draw both vectors.", 0.05, "read"),
        # No word asking to see anything: no wait.
        ("Find the angle between (−1, 1, 1) and (2, 2, 2).", 0.05, None),
        # A read later than the reply waits for one: no picture.
        ("Draw both vectors (−1, 1, 1) and (2, 2, 2).", 5.0, None),
        # Nothing maths about it (round 2's review: "show me something fun" waited 1.2 s).
        ("hi! show me something fun", 0.05, None),
    ],
)
async def test_a_message_asking_to_see_waits_for_a_late_read(
    line: str, after: float, asked: str | None
) -> None:
    task = asyncio.ensure_future(_late(_decision(subject="maths", picture="diagram"), after))
    ctx = _ctx(line, live_read=task)
    await ask_for_a_drawing(ctx, _settings(live_read_wait_seconds=0.5), None, _deadline(0.5))
    assert (ctx.drawing.asked if ctx.drawing is not None else None) == asked
    # Waited on, never cancelled: the figure read waits for the same read.
    assert not task.cancelled()
    task.cancel()


@pytest.mark.wall_clock
async def test_the_picture_wait_shares_the_reply_s_deadline() -> None:
    """The reply already waited out its time for the read: the contract waits no more."""
    task = asyncio.ensure_future(_late(_decision(subject="maths", picture="diagram"), 0.2))
    ctx = _ctx("Draw both vectors (−1, 1, 1) and (2, 2, 2).", live_read=task)
    loop = asyncio.get_running_loop()
    began = loop.time()
    await ask_for_a_drawing(ctx, _settings(), None, began)
    assert loop.time() - began < 0.1 and ctx.drawing is None
    task.cancel()


def _stream(pieces: list[str]) -> tuple[str, StreamAccum]:
    accum = StreamAccum()
    reply = ReplyFilter(accum, None)
    for piece in pieces:
        sent = reply.feed(piece)
        accum.parts.append(piece)
        accum.shown.append(sent)
    accum.shown.append(reply.flush())
    return "".join(accum.shown), accum


@pytest.mark.parametrize("size", [1, 2, 3, 7, 40, 1000])
def test_a_draw_block_never_streams_to_the_phone(size: int) -> None:
    pieces = [_REPLY[i : i + size] for i in range(0, len(_REPLY), size)]
    sent, accum = _stream(pieces)
    assert "```draw" not in sent and '"kind"' not in sent
    assert sent.startswith("Let $u$ and $v$ be the vectors.") and "70.53" in sent
    assert [body for _at, body in accum.drawings] == [_DESCRIPTION]


def test_a_block_closed_at_the_very_end_is_whole() -> None:
    sent, accum = _stream(["Done.\n\n```draw\n", _DESCRIPTION, "\n```"])
    assert sent == "Done.\n\n" and [body for _at, body in accum.drawings] == [_DESCRIPTION]


def test_other_fences_stream_as_written() -> None:
    reply = "Here:\n\n```python\nprint('draw')\n```\n\n```drawing\nnot ours\n```\nDone."
    sent, accum = _stream([reply[i : i + 3] for i in range(0, len(reply), 3)])
    assert sent == reply and accum.drawings == []


def test_an_unclosed_draw_block_is_never_shown() -> None:
    sent, accum = _stream(["Answer: 3.\n\n```draw\n", '{"kind":"space",', '"items":[]}'])
    assert sent == "Answer: 3.\n\n" and len(accum.drawings) == 1


_BLOCK = f"```draw\n{_DESCRIPTION}\n"


@pytest.mark.parametrize(
    ("reply", "shown", "kept"),
    [
        # A block closed with tildes, or with a longer run, is closed: the text after it shows.
        (f"Done.\n\n{_BLOCK}~~~\nAfter.", "Done.\n\nAfter.", 1),
        (f"Done.\n\n{_BLOCK}````\nAfter.", "Done.\n\nAfter.", 1),
        # An example of a block inside an outer fence is the example's content.
        (f"Like this:\n````markdown\n{_BLOCK}```\n````\nEnd.", None, 0),
        # "```draw" mid-line opens nothing.
        ("Write it as ```draw then JSON.\nEnd.", None, 0),
        # A block cut off at the reply's end runs to it.
        (f"Answer: 3.\n\n{_BLOCK}", "Answer: 3.\n\n", 1),
    ],
)
@pytest.mark.parametrize("size", [1, 5, 1000])
def test_one_rule_for_a_draw_block_live_and_saved(
    reply: str, shown: str | None, kept: int, size: int
) -> None:
    sent, accum = _stream([reply[i : i + size] for i in range(0, len(reply), size)])
    assert sent == (reply if shown is None else shown)
    assert len(accum.drawings) == kept
    saved, bodies = without_draw_blocks(reply)
    assert saved == sent and len(bodies) == kept


@pytest.mark.parametrize(
    ("first", "held"),
    [
        # A short run with text after it can never open a fence: it streams before its line ends.
        ("`useEffect` runs after", False),
        ("~5 min later the", False),
        ("``x`` and", False),
        # A run that may still grow into a fence waits for its line's end.
        ("``", True),
        ("~", True),
        ("```dra", True),
        ("   ~~~", True),
    ],
)
def test_only_a_line_that_may_open_a_fence_waits(first: str, held: bool) -> None:
    scan = DrawScan(lambda _body: None)
    assert (scan.feed(first) == "") is held


def test_text_taken_back_takes_its_drawings() -> None:
    accum = StreamAccum(parts=["a"], shown=["a"])
    accum.drawings = [(1, "kept"), (2, "taken")]
    accum.shown.append("b")
    accum.retract(1, 2)
    assert accum.drawings == [(1, "kept")]


async def test_a_checked_description_is_drawn_under_the_reply() -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.drawing = ReplyDrawing("read", descriptions=[_DESCRIPTION])
    text = "Let $u$ and $v$ be the vectors.\n\n**Answer** $\\theta \\approx 70.53^\\circ$"
    state = _state(ctx, text + "\n\n```mermaid\ngraph LR\n  O --> A\n```")
    out = await attach_drawing(state)
    assert out.startswith(text) and "```mermaid" not in out
    assert out.rstrip().endswith("```") and '"shape":"space"' in out
    assert ctx.drawing.drawn and state.committed == out


async def test_a_sideways_solver_pair_draws_with_cartesian_axes_once() -> None:
    question = (
        "Graph x=2-y for y between 0 and 1; x=y+4 for y between 0 and 1. Label intersections."
    )
    ctx = _ctx(question, live_read=_read(subject="maths", picture="graph"))
    ctx.drawing = ReplyDrawing("read", descriptions=[])
    ys = [i / 20 for i in range(101)]
    graph = {
        "type": "function",
        "variable": "y",
        "variable2": "y",
        "expr": "2-y",
        "expr2": "y+4",
        "points": [[y, 2 - y] for y in ys],
        "points2": [[y, y + 4] for y in ys],
    }
    text = f"```graph\n{json.dumps(graph)}\n```"
    out = await attach_drawing(_state(ctx, text))
    (plot,) = [json.loads(body) for _, _, body in iter_closed_fences(out, "graph")]
    assert plot["type"] == "plot"
    assert len(plot["curves"]) == 2
    for curve in plot["curves"]:
        assert all(0 <= y <= 1 for segment in curve["segments"] for _, y in segment)


async def test_a_pair_with_one_sideways_curve_draws_on_one_pair_of_axes() -> None:
    question = "Graph x=2-y and y=2x+1."
    ctx = _ctx(question, live_read=_read(subject="maths", picture="graph"))
    ctx.drawing = ReplyDrawing("read", descriptions=[])
    samples = [i / 20 for i in range(101)]
    graph = {
        "type": "function",
        "variable": "y",
        "variable2": "x",
        "points": [[y, 2 - y] for y in samples],
        "points2": [[x, 2 * x + 1] for x in samples],
    }
    out = await attach_drawing(_state(ctx, f"```graph\n{json.dumps(graph)}\n```"))
    (plot,) = [json.loads(body) for _, _, body in iter_closed_fences(out, "graph")]
    assert plot["type"] == "plot" and len(plot["curves"]) == 2


async def test_a_drawn_graph_takes_the_place_of_a_graph_of_its_curve_alone() -> None:
    """Round 3's c009 showed a solve's plot of the curve beside the drawn graph; a solver's
    number line and a chart are no graph of that curve, and stay (2026-11-15 review)."""
    line = "Let f(x) = x^2 - 4. Sketch the graph of f and solve x^2 - 4 < 0."
    ctx = _ctx(line, live_read=_read(subject="maths", picture="graph"))
    plot = {"kind": "plot", "items": [{"item": "curve", "name": "f", "y": "x^2 - 4"}]}
    ctx.drawing = ReplyDrawing("read", descriptions=[json.dumps(plot)])
    xs = [i / 4 for i in range(-12, 13)]
    curve = json.dumps([[x, x * x - 4] for x in xs])
    cube = json.dumps([[x, x**3] for x in xs])
    solved = f'```graph\n{{"type":"function","expr":"x^2 - 4","points":{curve}}}\n```'
    other = f'```graph\n{{"type":"function","expr":"x^3","points":{cube}}}\n```'
    line_fence = (
        '```graph\n{"type":"number_line","expr":"x^2 - 4 < 0","intervals":'
        '[{"start":-2,"end":2}]}\n```'
    )
    chart = '```chart\n{"mark":"line"}\n```'
    text = f"The vertex is (0, -4).\n\n{solved}\n\n{other}\n\n{line_fence}\n\n{chart}"
    out = await attach_drawing(_state(ctx, text))
    graphs = [body for _start, _end, body in iter_closed_fences(out, "graph")]
    assert len(graphs) == 3 and '"type":"plot"' in graphs[-1]
    assert '"x^2 - 4","points"' not in out and '"x^3"' in out and "number_line" in out
    assert "```chart" in out


def _instant(line: str, read: asyncio.Future[TurnDecision | None]) -> StreamContext:
    from app.services.solving import VerifiedMathBlock

    return _ctx(
        line,
        instant_reply="The maximum is 1/4.",
        verified_subject=VerifiedMathBlock(text="1/4"),
        live_read=read,
    )


@pytest.mark.wall_clock
@pytest.mark.parametrize(
    "line",
    [
        "Two cards are drawn from a deck. Find P(both aces).",
        "As shown, the triangle has sides 3, 4 and 5. Find its area.",
        "Find the x-intercepts of the graph of y = x^2 - 4.",
        "Solve x^2 - 5x + 6 = 0 and show your steps.",
        "A plot of land is 20 m by 30 m. Find its area.",
        "Find the area of the shaded region between y = x and y = x^2.",
        "Find the graphs' intersection of y = x and y = x^2.",
    ],
)
async def test_a_word_that_asks_for_no_picture_never_waits(line: str) -> None:
    """ "drawn", "as shown" and "the graph of" are no ask: whole words only (round 5)."""
    pending: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    loop = asyncio.get_running_loop()
    ctx = _instant(line, pending)
    began = loop.time()
    await drawing_turn.write_for_a_picture(ctx, _settings())
    pending.cancel()
    assert loop.time() - began < 0.1 and ctx.instant_reply is not None


@pytest.mark.parametrize(
    "line",
    [
        "Solve x^2 - 4 = 0 graphically.",
        "Use graphing to solve x^2 = 4.",
        "Find the vertex of y = x^2 - 4x. Graph of it please.",
        "Sketching: y = x^2 - 4, then find its roots.",
    ],
)
async def test_each_form_of_a_drawing_verb_waits_for_the_read(line: str) -> None:
    """ "graphically", "graphing", "Graph of it please": a read in at 0.05 s takes the card's
    place (round 6: whole words had lost these)."""
    late = asyncio.ensure_future(_late(_decision(subject="maths", picture="graph"), 0.05))
    ctx = _instant(line, late)
    await drawing_turn.write_for_a_picture(ctx, _settings())
    assert ctx.instant_reply is None


@pytest.mark.wall_clock
async def test_an_instant_card_waits_for_the_read_only_when_words_may_ask() -> None:
    """ "Show your steps" waited 1.2 s for a read that had not come (2026-11-15 review): a
    message whose words cannot ask to see a picture never waits. One that may waits up to
    the read's wait, and a read later than that keeps the card."""
    pending: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    loop = asyncio.get_running_loop()
    steps = _instant("Find the local maximum of f(x) = x/(1 + x)² and show your steps.", pending)
    began = loop.time()
    await drawing_turn.write_for_a_picture(steps, _settings())
    assert loop.time() - began < 0.1 and steps.instant_reply is not None
    sketch = _instant(_SKETCH, pending)
    began = loop.time()
    await drawing_turn.write_for_a_picture(sketch, _settings(live_read_wait_seconds=0.2))
    assert 0.15 < loop.time() - began < 0.5 and sketch.instant_reply is not None
    pending.cancel()


async def test_an_instant_card_gives_way_to_a_read_that_comes_within_the_wait() -> None:
    """The read decides, late or not: one answering within the wait takes the card's place."""
    sketch = _instant(
        _SKETCH, asyncio.ensure_future(_late(_decision(subject="maths", picture="graph"), 0.05))
    )
    await drawing_turn.write_for_a_picture(sketch, _settings())
    assert sketch.instant_reply is None


async def test_a_description_in_the_text_is_taken_out_and_drawn() -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.drawing = ReplyDrawing("read")
    out = await attach_drawing(_state(ctx, _REPLY))
    assert "```draw" not in out and "```geometry" in out


@pytest.mark.parametrize(
    ("drawing", "read", "description"),
    [
        # Not asked for one: the block goes, nothing is drawn.
        (None, {"subject": "maths", "picture": "diagram"}, _DESCRIPTION),
        # Asked on the message's words, then the read said no picture.
        (ReplyDrawing("words"), {"subject": "maths", "picture": "none"}, _DESCRIPTION),
        (ReplyDrawing("words"), {"subject": "everyday", "picture": "diagram"}, _DESCRIPTION),
        # A vector the question does not write: nothing left but the axes.
        (
            ReplyDrawing("read"),
            {"subject": "maths", "picture": "diagram"},
            json.dumps(
                {"kind": "space", "items": [{"item": "vector", "name": "w", "to": [3, 1, 4]}]}
            ),
        ),
    ],
)
async def test_a_description_not_wanted_or_not_held_draws_nothing(
    drawing: ReplyDrawing | None, read: dict[str, str], description: str
) -> None:
    ctx = _ctx(live_read=_read(**read), drawing=drawing)
    text = f"The angle is about 70.53°.\n\n```draw\n{description}\n```"
    out = await attach_drawing(_state(ctx, text))
    assert out.strip() == "The angle is about 70.53°."


async def test_a_stopped_reply_draws_nothing() -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.drawing = ReplyDrawing("read", descriptions=[_DESCRIPTION])
    out = await attach_drawing(_state(ctx, "The angle is", cancelled=True))
    assert out == "The angle is" and not ctx.drawing.drawn


async def test_a_drawn_graph_goes_under_the_empty_heading_the_reply_gave_it() -> None:
    """Lena n19 (STEM round, 2026-12-06): the description under "### Graph" went, and the
    graph came at the reply's end under an empty heading."""
    line = "Let f(x) = x^2 - 4. Sketch the graph of f."
    ctx = _ctx(line, live_read=_read(subject="maths", picture="graph"))
    plot = {"kind": "plot", "items": [{"item": "curve", "name": "f", "y": "x^2 - 4"}]}
    ctx.drawing = ReplyDrawing("read", descriptions=[json.dumps(plot)])
    text = "### Graph\n\n---\n\n### Vertex\n\nThe vertex is (0, -4)."
    out = await attach_drawing(_state(ctx, text))
    graph = next(fence for fence in iter_fences(out) if fence.lang == "graph")
    assert out.startswith("### Graph\n\n```graph") and '"type":"plot"' in out[: graph.end]
    assert out[graph.end :].lstrip().startswith("---\n\n### Vertex")


async def test_a_drawn_graph_goes_under_a_heading_its_stand_in_left_empty() -> None:
    """Review of #2897: a Mermaid sketch under "### Graph" goes beside the drawn graph,
    which then takes its place under the heading, not the reply's end."""
    line = "Let f(x) = x^2 - 4. Sketch the graph of f."
    ctx = _ctx(line, live_read=_read(subject="maths", picture="graph"))
    plot = {"kind": "plot", "items": [{"item": "curve", "name": "f", "y": "x^2 - 4"}]}
    ctx.drawing = ReplyDrawing("read", descriptions=[json.dumps(plot)])
    mermaid = "```mermaid\ngraph LR\n  A --> B\n```"
    text = f"### Graph\n\n{mermaid}\n\n---\n\n### Vertex\n\nThe vertex is (0, -4)."
    out = await attach_drawing(_state(ctx, text))
    assert "```mermaid" not in out
    graph = next(fence for fence in iter_fences(out) if fence.lang == "graph")
    assert out.startswith("### Graph\n\n```graph")
    assert out[graph.end :].lstrip().startswith("---\n\n### Vertex")


async def test_a_read_figure_goes_under_the_empty_heading_the_reply_gave_it() -> None:
    """The figure pass places its picture the same way (round 1 review)."""
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    figure = '```geometry\n{"type":"figure","shape":"cube"}\n```'
    ctx.figure = asyncio.ensure_future(asyncio.sleep(0, result=figure))
    state = _state(ctx, "### Diagram\n\n---\n\n### Answer\n\nThe angle is 70.53°.")
    out = await figure_turn.attach_figure(state)
    assert out == f"### Diagram\n\n{figure}\n\n---\n\n### Answer\n\nThe angle is 70.53°.\n"


@pytest.mark.parametrize(
    ("read_fence", "both"),
    [
        # The read's figure of the kind the reply drew stands aside for it.
        ('```geometry\n{"type":"figure","shape":"cube"}\n```', False),
        # One of the other kind joins it: a reply may carry a figure and a graph.
        ('```graph\n{"type":"function","expr":"x"}\n```', True),
    ],
)
async def test_one_picture_of_each_kind(read_fence: str, both: bool) -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.drawing = ReplyDrawing("read", descriptions=[_DESCRIPTION])
    ctx.figure = asyncio.ensure_future(asyncio.sleep(0, result=read_fence))
    state = _state(ctx, "Let $u$ and $v$ be the vectors.")
    state.text = await attach_drawing(state)
    out = await figure_turn.attach_figure(state)
    assert out.count("```geometry") == 1
    assert ("```graph" in out) == both


# The 2026-11-15 reviews' look-alikes: a word that may ask to see a picture, and a read
# that says the message asks for none. The read keeps the card, never a word.
_NO_PICTURE = [
    "Find the x-intercepts of the graph of y = x^2 - 4.",
    "Find the x-intercepts of the graph y = x^2 - 4.",
    "Find the gradient of the graph of y = x^3 at x = 2.",
    "Find the point on the graph of y = x^2 where the gradient is 4.",
    "Find the coordinates of the points on the graph of y = x^3 - 3x where the tangent is horizontal.",
    "What is the vertex of the parabola? Don't draw anything, just give the coordinates: "
    "y = x^2 - 4x + 1",
    "If you draw two cards from a deck of 52, what is the probability both are aces?",
    "A rectangular plot is 20 m long and 15 m wide. Find its area.",
    "Find the area of the plot if it measures 12 m by 8 m.",
    "No need to sketch it, just find the roots of x^2 - 5x + 6 = 0.",
    "A lamp shade is a frustum with radii 10 cm and 20 cm and height 15 cm. Find its volume.",
    "Find dy/dx for y = x^2 sin x; I will graph it myself later.",
]
# A picture asked for, as the read says it: the card gives way.
_A_PICTURE = [
    "Find the area enclosed by f(x) = 4 - x^2 and g(x) = 3x. Show the curves and shade the region.",
    "Find the area enclosed by f(x) = ln x and the x-axis from x = 1 to x = e. Show it on a graph.",
    "Find the local maximum of f(x) = x/(1 + x)^2, and sketch its graph.",
    "Find the area between y = x^2 and y = 2x and shade the region.",
    "Find the stationary points of y = x^3 - 3x and visualize the curve.",
    "Find the turning points of y = x^3 - 3x and represent them on a graph.",
]


@pytest.mark.parametrize("line", _NO_PICTURE)
async def test_an_instant_card_stays_when_the_read_asks_for_no_picture(line: str) -> None:
    ctx = _instant(line, _read(subject="maths"))
    await drawing_turn.write_for_a_picture(ctx, _settings())
    assert ctx.instant_reply is not None


@pytest.mark.parametrize("line", _A_PICTURE)
async def test_an_instant_card_gives_way_when_the_read_asks_for_a_picture(line: str) -> None:
    ctx = _instant(line, _read(subject="maths", picture="graph"))
    await drawing_turn.write_for_a_picture(ctx, _settings())
    assert ctx.instant_reply is None


async def test_a_drawing_that_runs_too_long_is_cut_off_and_the_reply_stands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Drawing runs in the SymPy pool under the solve timeout, whose worker is killed when it
    runs over (``core.sympy_executor``): a description that spins never holds the turn."""
    from app.core import sympy_executor

    asked: dict[str, float] = {}

    async def spins(fn: Any, *args: Any, **kwargs: Any) -> Any:
        asked["timeout"] = kwargs["timeout"]
        raise TimeoutError

    monkeypatch.setattr(sympy_executor, "run_sympy", spins)
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.drawing = ReplyDrawing("read", descriptions=[_DESCRIPTION])
    out = await attach_drawing(_state(ctx, "Let $u$ and $v$ be the vectors."))
    assert out == "Let $u$ and $v$ be the vectors." and not ctx.drawing.drawn
    assert asked["timeout"] == _settings().stem_solve_timeout_seconds


async def test_an_instant_card_that_gives_way_gets_the_draw_contract_in_the_real_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reply path in its own order (``stream_pipeline._produce_reply``): the card gives
    way, the tool loop runs, the read's decision asks for the drawing, and the reply's model
    is called with the ```draw contract, the solve's card kept for it to write around (PR
    #2468 review: the card lost and no contract)."""
    from app.modules.chat.transport import stream_pipeline
    from app.services.solving import VerifiedMathBlock

    sent: list[list[dict[str, Any]]] = []

    async def no_tool_loop(*_args: Any, **_kwargs: Any) -> None:
        return None

    async def reply(*_args: Any, **kwargs: Any) -> Any:
        ctx_arg = _args[3]
        sent.append(list(ctx_arg.prompt_messages))
        yield "The maximum is 1/4."

    monkeypatch.setattr(stream_pipeline, "run_tool_loop_path", no_tool_loop)
    monkeypatch.setattr(stream_pipeline, "run_llm_token_stream", reply)
    solved = VerifiedMathBlock(text="1/4")
    ctx = _ctx(
        _SKETCH,
        instant_reply="The maximum is 1/4.",
        verified_subject=solved,
        live_read=_read(subject="maths", picture="graph", effort="low"),
    )
    settings = _settings(image_search_enabled=False)
    tokens = [
        token
        async for token in stream_pipeline._produce_reply(
            turn_deps(), cast("Redis", None), settings, ctx, usage={}, accum=StreamAccum(),
            should_cancel=None, outcome=None, on_status=None, on_reasoning=None,
        )
    ]  # fmt: skip
    assert tokens == ["The maximum is 1/4."] and ctx.instant_reply is None
    assert ctx.drawing is not None and ctx.drawing.asked == "read"
    assert any(DRAW_CONTRACT in str(message.get("content")) for message in sent[0])
    assert ctx.verified_subject is solved


async def test_a_physics_card_with_its_graph_against_time_gets_no_second_graph() -> None:
    from app.services.solving import VerifiedPhysicsBlock

    graphed = VerifiedPhysicsBlock(
        text="v = 4 m/s", subject="physics", canonical_fences=[{"type": "trajectory"}]
    )
    for verified, asked in (
        (graphed, False),
        (VerifiedPhysicsBlock(text="v", subject="physics"), True),
    ):
        ctx = _ctx(verified_subject=verified)
        read = _decision(subject="physics", picture="graph")
        await ask_for_a_drawing(ctx, _settings(), read, _deadline())
        assert (ctx.drawing is not None) is asked


async def test_a_physics_instant_card_gives_way_to_an_asked_graph_it_lacks() -> None:
    from app.services.solving import VerifiedPhysicsBlock

    for fences, kept in (([], False), ([{"type": "trajectory"}], True)):
        verified = VerifiedPhysicsBlock(text="v", subject="physics", canonical_fences=fences)
        read = asyncio.ensure_future(_late(_decision(subject="physics", picture="graph"), 0.01))
        ctx = _ctx(_SKETCH, instant_reply="v = 4 m/s", verified_subject=verified, live_read=read)
        await write_for_a_picture(ctx, _settings(live_read_wait_seconds=0.5))
        assert (ctx.instant_reply is not None) is kept


_U5_088 = (
    "A particle P moves along a straight line OX with acceleration 3.5t m/s². When t = 2 s, "
    "P is 10 m from O and has velocity 15 m/s. Find the velocity and the displacement when "
    "t = 5 s. Draw the velocity–time graph and show the distance covered between t = 2 and "
    "t = 5 as an area."
)


async def test_a_physics_turn_the_read_calls_maths_is_drawn_with_its_motion() -> None:
    """u5-088 on the phone was read "maths": its readers' physics still reads its v(t) (PR
    #2486 review), and a physics card with its graph against time gets no second graph."""
    from app.services.solving import VerifiedPhysicsBlock

    plot = {"kind": "plot", "items": [{"item": "curve", "name": "v", "y": "1.75t^2 + 8"}]}
    ctx = _ctx(
        _U5_088,
        live_read=_read(subject="maths", picture="graph"),
        verified_subject=VerifiedPhysicsBlock(text="v = 51.75 m/s", subject="physics"),
    )
    ctx.drawing = ReplyDrawing("read", descriptions=[json.dumps(plot)])
    out = await attach_drawing(_state(ctx, "v(5) = 51.75 m/s"))
    assert ctx.drawing.drawn and "v = 7t²/4 + 8" in out
    graphed = VerifiedPhysicsBlock(
        text="v", subject="physics", canonical_fences=[{"type": "trajectory"}]
    )
    ctx = _ctx(_U5_088, verified_subject=graphed)
    await ask_for_a_drawing(
        ctx, _settings(), _decision(subject="maths", picture="graph"), _deadline()
    )
    assert ctx.drawing is None


_TWO_SKETCHES = (
    "a) Sketch the graph of y = x^2 - 4x + 3 and find its roots.\n"
    "b) Sketch the graph of y = 2x + 1 and find where it crosses the y-axis."
)


def _plot(part: str | None, curve: str) -> str:
    body: dict[str, Any] = {"kind": "plot", "items": [{"item": "curve", "name": "f", "y": curve}]}
    if part is not None:
        body["part"] = part
    return json.dumps(body)


def _parts_reply() -> str:
    return (
        "**(a) Roots**\n\n$x = 1$ or $x = 3$\n\n**Answer (a)**\n\n"
        "```answer\nverified: false\nx = 1, x = 3\n```\n\n---\n\n"
        "**(b) Where it crosses the y-axis**\n\n$y = 1$\n\n**Answer (b)**\n\n"
        "```answer\nverified: false\n(0, 1)\n```\n\nThe roots are 1 and 3; the line meets the y-axis at 1."
    )


async def test_each_part_s_picture_goes_right_after_that_part_is_answered() -> None:
    """Owner (2026-11-21): a question in parts that needs a picture for each part gets each
    one right after its part is answered, never all of them together at the end."""
    ctx = _ctx(_TWO_SKETCHES, live_read=_read(subject="maths", picture="graph"))
    ctx.drawing = ReplyDrawing(
        "read", descriptions=[_plot("a", "x^2 - 4x + 3"), _plot("b", "2x + 1")]
    )
    out = await attach_drawing(_state(ctx, _parts_reply()))
    graphs = list(iter_fences(out))
    plots = [fence for fence in graphs if fence.lang == "graph"]
    assert len(plots) == 2
    first, second = (out[fence.start : fence.end] for fence in plots)
    assert "4x" in first and "4x" not in second and "2x" in second
    assert out.index("x = 1, x = 3\n```") < plots[0].start < out.index("**(b) Where")
    assert out.index("(0, 1)\n```") < plots[1].start < out.index("The roots are 1 and 3")
    assert ctx.drawing.fences and len(ctx.drawing.fences) == 2


async def test_a_description_naming_no_part_goes_after_the_part_that_writes_its_curve() -> None:
    """The model often leaves "part" out (live, 2026-11-21: two blocks, neither named): the
    lettered part of the question whose own words hold the curve is its part."""
    ctx = _ctx(_TWO_SKETCHES, live_read=_read(subject="maths", picture="graph"))
    ctx.drawing = ReplyDrawing(
        "read", descriptions=[_plot(None, "x^2 - 4*x + 3"), _plot(None, "2*x + 1")]
    )
    out = await attach_drawing(_state(ctx, _parts_reply()))
    plots = [fence for fence in iter_fences(out) if fence.lang == "graph"]
    assert len(plots) == 2
    assert out.index("x = 1, x = 3\n```") < plots[0].start < out.index("**(b) Where")
    assert out.index("(0, 1)\n```") < plots[1].start < out.index("The roots are 1 and 3")


async def test_a_description_no_one_part_holds_goes_under_the_reply_as_before() -> None:
    question = "Let f(x) = x^2 - 1.\na) Sketch f.\nb) Find its roots."
    ctx = _ctx(question, live_read=_read(subject="maths", picture="graph"))
    ctx.drawing = ReplyDrawing("read", descriptions=[_plot(None, "x^2 - 1")])
    reply = (
        "**(a) Sketch**\n\nA parabola.\n\n**(b) Roots**\n\n$x = \\pm 1$\n\nThe roots are -1 and 1."
    )
    out = await attach_drawing(_state(ctx, reply))
    plot = next(fence for fence in iter_fences(out) if fence.lang == "graph")
    assert plot.start > out.index("The roots are -1 and 1")


_BARE = (
    '```geometry\n{"type":"figure","shape":"rectangle","points":[{"name":"_0","x":0,"y":0},'
    '{"name":"_1","x":3,"y":0}],"segments":[{"a":"_0","b":"_1"}]}\n```'
)
_NAMED = _BARE.replace('{"a":"_0","b":"_1"}', '{"a":"_0","b":"_1","label":"8 cm"}')


_TICKETS = "tickets are $8 for adults and $5 for kids. 40 tickets sold for $260. how many of each?"
_CIRCLE = "what is the formula for the area of a circle?"


@pytest.mark.parametrize(
    ("follow", "fence", "problem", "kept"),
    [
        ("draw", _BARE, _TICKETS, False),
        ("draw", _NAMED, _TICKETS, True),
        ("none", _BARE, _TICKETS, True),
        # A problem that states no number: a bare shape is its picture (review).
        ("draw", _BARE, _CIRCLE, True),
    ],
)
async def test_a_described_picture_of_the_chat_s_problem_must_name_something(
    monkeypatch: pytest.MonkeyPatch, follow: str, fence: str, problem: str, kept: bool
) -> None:
    """ "can u show me a picture" after 40 tickets at $8 and $5 got a bare rectangle (QA
    round, 2026-11-22); a picture asked for in the message's own words keeps its figure."""

    async def described(*_args: Any) -> list[str]:
        return [fence]

    monkeypatch.setattr(drawing_turn, "_described", described)
    ctx = _ctx(
        "can u show me a picture",
        live_read=_read(subject="maths", picture="diagram", follow=follow),
        recent_messages=[
            SimpleNamespace(role="user", content=problem),
            SimpleNamespace(role="assistant", content="Here is how."),
        ],
    )
    ctx.drawing = ReplyDrawing("read", descriptions=['{"kind":"figure"}'])
    out = await attach_drawing(_state(ctx, "Forty tickets at $8 and $5."))
    assert (fence in out) is kept


_MISNAMED_CIRCUIT = (
    "Here is the circuit diagram:\n\n```circuit\n"
    '{"kind": "circuit", "arrangement": "parallel", "supply": "12V", '
    '"resistors": ["Bulb 1", "Bulb 2"]}\n```\n\nEach bulb has its own path.'
)


async def test_a_description_in_another_fence_is_never_shown() -> None:
    # Physics round (2026-12-02): a circuit written in ```circuit and a vectors block in
    # ```json were shown as source above "I couldn't draw this diagram".
    line = "Draw a circuit diagram of a battery with two bulbs connected in parallel."
    ctx = _ctx(line, live_read=_read(subject="physics", picture="diagram"))
    out = await attach_drawing(_state(ctx, _MISNAMED_CIRCUIT))
    assert "```circuit" not in out and "Here is the circuit diagram:" not in out
    assert "Each bulb has its own path." in out


async def test_a_described_circuit_in_another_fence_is_drawn() -> None:
    line = "Draw a circuit diagram of a battery with two bulbs connected in parallel."
    ctx = _ctx(line, live_read=_read(subject="physics", picture="diagram"))
    ctx.drawing = ReplyDrawing("read", subject="physics")
    out = await attach_drawing(_state(ctx, _MISNAMED_CIRCUIT))
    assert "```circuit" not in out and "```simulation" in out
    assert '"title_key":"illustration"' in out


async def test_a_json_fence_on_a_turn_that_asks_for_no_picture_stays() -> None:
    text = 'Use this config:\n\n```json\n{"kind": "service", "port": 80}\n```\n'
    ctx = _ctx("Write me a service config.", live_read=_read(subject="everyday", picture="none"))
    assert await attach_drawing(_state(ctx, text)) == text


@pytest.mark.parametrize("count", [0, 2, 3])
async def test_two_linear_equations_draw_the_verified_lines_and_crossing(count: int) -> None:
    question = "Solve 2x+y=7 and x-y=2 graphically. Show the lines and label where they meet."
    ctx = _ctx(question, live_read=_read(subject="maths", picture="graph"))
    items = [
        {"item": "curve", "name": "f", "y": "7-2x"},
        {"item": "curve", "name": "g", "y": "x-2"},
        {"item": "points", "of": "f", "show": ["crossings"]},
    ]
    body = json.dumps({"kind": "plot", "items": items[:count]})
    ctx.drawing = ReplyDrawing("read", descriptions=[body] if count else [])
    out = await attach_drawing(_state(ctx, "They meet at (3, 1)."))
    (plot,) = [json.loads(body) for _, _, body in iter_closed_fences(out, "graph")]
    assert len(plot["curves"]) == 2
    assert any((p["x"], p["y"]) == (3, 1) and p["label"] for p in plot["points"])


@pytest.mark.parametrize("picture", ["graph", "none"])
async def test_equation_tails_are_not_level_lines(picture: str) -> None:
    ctx = _ctx("Sketch 3x - y = 7.", live_read=_read(subject="maths", picture=picture))
    items = [{"item": "curve", "name": "f", "y": "7"}]
    ctx.drawing = ReplyDrawing("words", descriptions=[json.dumps({"kind": "plot", "items": items})])
    assert await attach_drawing(_state(ctx, "The line.")) == "The line."


@pytest.mark.parametrize("intercept", [-1, 0])
async def test_plot_with_line_replaces_only_a_complete_match(intercept: int) -> None:
    line = "Graph y = x^2 - 4 and y = 2x - 1. Find and label both intersections."
    ctx = _ctx(line, live_read=_read(subject="maths", picture="graph"))
    items = [
        {"item": "curve", "name": "f", "y": "x^2-4"},
        {"item": "line", "name": "g", "y": "2x-1"},
        {"item": "points", "of": "f", "show": ["crossings"]},
    ]
    ctx.drawing = ReplyDrawing("read", descriptions=[json.dumps({"kind": "plot", "items": items})])
    # The solver's 96 samples and the checked plot round independently.
    xs = [-10 + 20 * i / 95 for i in range(96)]
    original = {
        "type": "function",
        "expr": "x^2-4",
        "expr2": f"2x+{intercept}",
        "points": [[x, x * x - 4] for x in xs],
        "points2": [[round(x, 4), round(2 * x + intercept, 4)] for x in xs],
    }
    text = "(-1, -3) and (3, 5)\n\n```graph\n" + json.dumps(original) + "\n```"
    out = await attach_drawing(_state(ctx, text))
    graphs = [json.loads(body) for _, _, body in iter_closed_fences(out, "graph")]
    assert len(graphs) == (1 if intercept == -1 else 2)
    assert graphs[-1]["type"] == "plot" and len(graphs[-1]["lines"]) == 1


@pytest.mark.parametrize("item", ["", "line", "curve"])
async def test_far_crossing_is_in_the_window(item: str) -> None:
    ctx = _ctx(
        "Solve 2x-y=198 and x+y=102 graphically. Label the point of intersection.",
        live_read=_read(subject="maths", picture="graph"),
    )
    items = [{"item": item, "y": "2x-198"}, {"item": item, "y": "102-x"}]
    body = json.dumps({"kind": "plot", "items": items})
    ctx.drawing = ReplyDrawing("read", descriptions=[body] if item else [])
    out = await attach_drawing(_state(ctx, "They meet at (100, 2)."))
    (plot,) = [json.loads(body) for _, _, body in iter_closed_fences(out, "graph")]
    assert plot["x_min"] < 100 < plot["x_max"]
    assert any((p["x"], p["y"]) == (100, 2) and p["label"] for p in plot["points"])


@pytest.mark.parametrize(
    "question",
    [
        "Graph x+y=2 and x-y=4 for x>1",
        "Graph y=(x^2-x)/x and x+y=2",
        "Graph xy=2 and x+y=2",
        "Graph x+y=2 and x-y=4 and y=5",
        "Graph x=3 and y=4",
    ],
)
async def test_no_partial_or_domain_losing_system_plot(question: str) -> None:
    ctx = _ctx(question, live_read=_read(subject="maths", picture="graph"))
    ctx.drawing = ReplyDrawing("read")
    assert await attach_drawing(_state(ctx, "Working.")) == "Working."


@pytest.mark.parametrize("height, count", [(1 / 3, 1), (0.334, 2)])
async def test_fractional_level_line_rounding(height: float, count: int) -> None:
    ctx = _ctx("Graph y=x^2 and y=1/3.", live_read=_read(subject="maths", picture="graph"))
    items = [{"item": "curve", "y": "x^2"}, {"item": "line", "y": "1/3"}]
    ctx.drawing = ReplyDrawing("read", descriptions=[json.dumps({"kind": "plot", "items": items})])
    xs = [-10 + 20 * i / 95 for i in range(96)]
    original = {
        "type": "function",
        "expr": "x^2",
        "expr2": str(height),
        "points": [[x, x * x] for x in xs],
        "points2": [[round(x, 4), round(height, 4)] for x in xs],
    }
    out = await attach_drawing(_state(ctx, "```graph\n" + json.dumps(original) + "\n```"))
    graphs = [json.loads(body) for _, _, body in iter_closed_fences(out, "graph")]
    assert len(graphs) == count
    assert graphs[-1]["type"] == "plot" and len(graphs[-1]["lines"]) == 1


@pytest.mark.parametrize("count", [1, 2])
async def test_distinct_named_domains_do_not_become_one_piecewise_curve(count: int) -> None:
    question = (
        "Graph f(x)=x^2 for x<0; g(x)=x+2 for x>0. "
        "Label intersections and shade any enclosed region."
    )
    ctx = _ctx(question, live_read=_read(subject="maths", picture="graph"))
    pieces = [{"y": "x^2", "when": "x<0"}, {"y": "x+2", "when": "x>0"}]
    items = [{"item": "curve", "name": "f", "pieces": pieces[:count]}]
    ctx.drawing = ReplyDrawing("read", descriptions=[json.dumps({"kind": "plot", "items": items})])
    xs = [-4 + 8 * i / 95 for i in range(96)]
    original = {
        "type": "function",
        "expr": "x^2",
        "expr2": "x + 2",
        "points": [[x, x * x] for x in xs],
        "points2": [[x, x + 2] for x in xs],
    }
    out = await attach_drawing(_state(ctx, "```graph\n" + json.dumps(original) + "\n```"))
    (plot,) = [json.loads(body) for _, _, body in iter_closed_fences(out, "graph")]
    assert plot["type"] == "plot" and len(plot["curves"]) == 2
    assert all(c["label"] for c in plot["curves"])
    assert {p["y"] for p in plot["points"] if p["open"]} == {0, 2}
    assert not plot["regions"]


@pytest.mark.parametrize("graph", [False, True])
async def test_server_completes_a_graph_only_when_requested(graph: bool) -> None:
    ctx = _ctx(
        "Find the Taylor polynomial of degree 4 for cos(2x) at 0.",
        live_read=_read(subject="maths", picture="graph" if graph else "none"),
    )
    ctx.drawing = ReplyDrawing("read", descriptions=[])
    out = await attach_drawing(_state(ctx, "The expansion."))
    plots = [json.loads(body) for _, _, body in iter_closed_fences(out, "graph")]
    if graph:
        assert len(plots) == 1 and len(plots[0]["curves"]) == 2
    else:
        assert out == "The expansion."
