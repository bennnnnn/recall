"""A picture a maths question asks to see is drawn beside the reply and added under it.

The textbook run (2026-11-13) asked to draw a rhombus, a cube, points in four quadrants
and more, and got none of them: no solver read those requests, and the model was told
not to draw. The turn's read says a maths question asks for a picture; maths reads what
to draw and draws it from the question's own values while the reply streams; finalize
adds it under the reply, unless the reply already holds the server's picture.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.orm import User
from app.modules.chat import figure_turn
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES, FinalizeState
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.services.solving import VerifiedMathBlock, VerifiedPhysicsBlock
from app.tests.modules.chat.chat_test_support import turn_deps

_FENCE = '```geometry\n{"type":"figure","shape":"cube","points":[{"name":"a","x":0,"y":0},{"name":"b","x":1,"y":0}],"segments":[{"a":"a","b":"b","label":"3 cm"}]}\n```'
_QUESTION = "Find the volume of a cube with sides of 4 m, and draw the cube."


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def _ctx(line: str = _QUESTION, **fields: Any) -> StreamContext:
    user = User(id=uuid4(), name="Bini", plan="pro", emoji_use="some", locale="en")
    ctx = StreamContext(
        user_id=user.id,
        chat_id=uuid4(),
        model="smart-chat",
        prompt_messages=[{"role": "user", "content": line}],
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


def _state(ctx: StreamContext, text: str, settings: Settings | None = None) -> FinalizeState:
    return FinalizeState(
        deps=turn_deps(),
        settings=settings or _settings(),
        ctx=ctx,
        raw=text,
        text=text,
        usage={},
        outcome=TurnOutcome(),
        was_cancelled=False,
        should_cancel=None,
    )


def _read(**fields: Any) -> asyncio.Future[TurnDecision | None]:
    """The turn's read, already answered (a streamed reply waits for it before finalize)."""
    read: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    read.set_result(TurnDecision(live=False, think=False, **fields))
    return read


class _Figure:
    """Maths' figure, with the read and the build stood in for."""

    def __init__(self, fence: str | None = _FENCE) -> None:
        self.fence = fence
        self.asked: list[tuple[str, list[str]]] = []
        # Each draw's ``asked``: the message asked to see it (True) or it only helps teach.
        self.modes: list[bool] = []

    async def draw(
        self, question: str, earlier: Any, settings: Settings, *, asked: bool = True
    ) -> str | None:
        self.asked.append((question, list(earlier)))
        self.modes.append(asked)
        return self.fence

    def shown(self, verified: Any) -> bool:
        from app.modules.math.figure.substitutes import verified_picture

        return verified_picture(verified)

    def whole(self, text: str) -> bool:
        from app.modules.math.figure.substitutes import holds_whole_picture

        return holds_whole_picture(text)

    def adds_to(self, text: str, fence: str) -> bool:
        from app.modules.math.figure.substitutes import adds_to

        return adds_to(text, fence)

    def without_substitutes(self, text: str, fence: str, user_text: str = "") -> str:
        from app.modules.math.figure.substitutes import without_substitutes

        return without_substitutes(text, fence)


@pytest.fixture
def figure(monkeypatch: pytest.MonkeyPatch) -> _Figure:
    stand_in = _Figure()
    monkeypatch.setattr(figure_turn, "subject_figure", lambda *_: stand_in)
    return stand_in


async def test_a_maths_picture_request_is_drawn_under_the_reply(figure: _Figure) -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    text = await figure_turn.attach_figure(_state(ctx, "**Answer**\n\n$V = 64\\ m^3$"))
    assert text.endswith(_FENCE + "\n")
    assert figure.asked == [(_QUESTION, [])]
    assert figure.modes == [True]


@pytest.mark.parametrize(
    "read",
    [
        {"subject": "maths", "picture": "photo"},
        {"subject": "maths", "picture": "molecule"},
        {"subject": "physics", "picture": "photo"},
        {"subject": "everyday", "picture": "graph"},
    ],
)
async def test_no_picture_without_a_maths_picture_read(
    figure: _Figure, read: dict[str, str]
) -> None:
    ctx = _ctx(live_read=_read(**read))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "Reply."))
    assert text == "Reply."
    assert figure.asked == []


@pytest.mark.parametrize(
    ("picture", "asked"), [("diagram", True), ("graph", True), ("none", False)]
)
async def test_a_physics_question_gets_its_picture_asked_or_not(
    figure: _Figure, picture: str, asked: bool
) -> None:
    """Textbook round, 2026-11-25: 66 of 77 physics questions that needed a picture drew
    none, 61 of them because the read said the student asked to see nothing. A physics
    question gets the picture it is taught from either way (owner: "Diagrams must be
    drawn"), started beside the reply and added under it."""
    ctx = _ctx(live_read=_read(subject="physics", picture=picture))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    text = await figure_turn.attach_figure(_state(ctx, "Reply."))
    assert text.endswith(_FENCE + "\n") and figure.modes == [asked]


async def test_physics_teaching_pictures_follow_the_teaching_switch(figure: _Figure) -> None:
    ctx = _ctx(live_read=_read(subject="physics", picture="none"))
    ctx.figure = figure_turn.start_figure(_settings(teaching_figures_enabled=False), ctx)
    state = _state(ctx, "Reply.", _settings(teaching_figures_enabled=False))
    assert await figure_turn.attach_figure(state) == "Reply." and figure.modes == []


async def test_a_read_that_never_came_draws_nothing(figure: _Figure) -> None:
    async def never() -> TurnDecision | None:
        raise asyncio.CancelledError

    ctx = _ctx(live_read=asyncio.ensure_future(never()))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert await figure_turn.attach_figure(_state(ctx, "Reply.")) == "Reply."


def test_no_read_starts_no_picture(figure: _Figure) -> None:
    assert figure_turn.start_figure(_settings(), _ctx(live_read=None)) is None


async def test_a_turn_whose_solve_drew_the_graph_reads_none(figure: _Figure) -> None:
    graph = {"type": "function", "expr": "x", "points": [[0, 0], [1, 1]]}
    verified = VerifiedMathBlock(text="", canonical_fence=graph)
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"), verified_subject=verified)
    assert figure_turn.start_figure(_settings(), ctx) is None


async def test_a_reply_made_without_a_solve_waits_for_no_picture(figure: _Figure) -> None:
    # "What time is it in Tokyo?" waited 1.7 s at finalize for a read that said no picture.
    ctx = _ctx("What time is it in Tokyo?", live_read=_read(), instant_reply="It is 3:04 pm.")
    assert figure_turn.start_figure(_settings(), ctx) is None


async def test_a_flowchart_always_stays(figure: _Figure) -> None:
    # "Show the steps as a flow diagram" lost its Mermaid when every one was stripped.
    line = "Graph y = 2x + 1 and show the steps as a flow diagram."
    ctx = _ctx(line, live_read=_read(subject="maths", picture="graph"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    reply = "The steps:\n\n```mermaid\nflowchart TD\n  A[Start] --> B[Plot]\n```"
    text = await figure_turn.attach_figure(_state(ctx, reply))
    assert "```mermaid" in text and text.endswith(_FENCE + "\n")


async def test_the_switch_turns_it_off(figure: _Figure) -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    assert figure_turn.start_figure(_settings(figure_read_enabled=False), ctx) is None


async def test_a_reply_holding_the_server_s_picture_gets_no_second(figure: _Figure) -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="graph"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    reply = 'Here.\n\n```graph\n{"type":"function","expr":"x","points":[[0,0],[1,1]]}\n```'
    assert await figure_turn.attach_figure(_state(ctx, reply)) == reply
    await asyncio.sleep(0)
    assert ctx.figure is not None and ctx.figure.cancelled()


async def test_the_model_s_own_sketch_goes_when_the_picture_comes(figure: _Figure) -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="graph"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    reply = "Order: $-1.2 < 0.5$\n\n```text\n←────●────────●────→\n    -1.2     0.5\n```"
    text = await figure_turn.attach_figure(_state(ctx, reply))
    assert "```text" not in text
    assert text.startswith("Order:") and text.endswith(_FENCE + "\n")


async def test_a_slow_picture_is_left_out(figure: _Figure, monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(*_args: Any, **_kwargs: Any) -> str:
        await asyncio.sleep(5)
        return _FENCE

    monkeypatch.setattr(figure, "draw", slow)
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    state = _state(ctx, "Reply.", _settings(figure_wait_seconds=0.05))
    assert await figure_turn.attach_figure(state) == "Reply."
    await asyncio.sleep(0)
    assert ctx.figure is not None and ctx.figure.cancelled()


async def test_a_picture_that_fails_leaves_the_reply(
    figure: _Figure, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_args: Any, **_kwargs: Any) -> str:
        raise RuntimeError("no picture")

    monkeypatch.setattr(figure, "draw", broken)
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert await figure_turn.attach_figure(_state(ctx, "Reply.")) == "Reply."


async def test_draw_it_reads_the_earlier_question(figure: _Figure) -> None:
    earlier = SimpleNamespace(role="user", content="A rhombus has diagonals 10 cm and 24 cm.")
    reply = SimpleNamespace(role="assistant", content="Its side is 13 cm.")
    line = SimpleNamespace(role="user", content="draw it")
    ctx = _ctx(
        "draw it",
        live_read=_read(subject="maths", picture="diagram", follow="draw"),
        recent_messages=[earlier, reply, line],
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    await figure_turn.attach_figure(_state(ctx, "Here it is."))
    assert figure.asked == [("draw it", ["A rhombus has diagonals 10 cm and 24 cm."])]


async def test_a_question_that_stands_alone_is_read_without_the_earlier_ones(
    figure: _Figure,
) -> None:
    """The owner's chat (2026-11-20): a rectangle's area and perimeter after a question about
    vectors drew nothing; read beside the vectors, the figure read said "no picture". A
    message the read calls standalone (follow none) is read by itself."""
    earlier = SimpleNamespace(role="user", content="Resolve 60 N at 30° into two components.")
    reply = SimpleNamespace(role="assistant", content="52 N and 30 N.")
    question = "If the length of a rectangle is 4 and the width 5, what is the area?"
    line = SimpleNamespace(role="user", content=question)
    ctx = _ctx(
        question,
        live_read=_read(subject="maths", picture="none", follow="none"),
        recent_messages=[earlier, reply, line],
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    await figure_turn.attach_figure(_state(ctx, "**Answer**\n\n$A = 20$"))
    assert figure.asked == [(question, [])]


_VECTORS = "Resolve 60 N at 30° from the horizontal into two components."
_RECTANGLE = "If the length of a rectangle is 4 and the width 5, what is the area?"


def _chat(*lines: str) -> list[SimpleNamespace]:
    out = []
    for text in lines:
        out += [
            SimpleNamespace(role="user", content=text),
            SimpleNamespace(role="assistant", content="…"),
        ]
    return out[:-1]


async def test_draw_it_reads_the_problem_and_its_follow_ups_not_the_older_chat(
    figure: _Figure, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner's chat (2026-11-20): vectors, then a rectangle, "Find the diagonal", "Draw
    it". Read beside the vectors, "Draw it" drew nothing and the reply said it could not.
    The referent read names the rectangle; the figure reads it and the follow-up since."""
    from app.modules.chat.decision import referent_read

    async def named(*_: Any, **__: Any) -> referent_read.Referent:
        return referent_read.Referent(_RECTANGLE)

    monkeypatch.setattr(referent_read, "referent_for_turn", named)
    ctx = _ctx(
        "Draw it",
        live_read=_read(subject="maths", picture="diagram", follow="draw"),
        recent_messages=_chat(_VECTORS, _RECTANGLE, "Find the diagonal", "Draw it"),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    await figure_turn.attach_figure(_state(ctx, "Here it is."))
    assert figure.asked == [("Draw it", [_RECTANGLE, "Find the diagonal"])]


async def test_a_follow_up_reads_the_problem_it_continues(
    figure: _Figure, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.modules.chat.decision import referent_read

    async def continued(*_: Any) -> str:
        return f"{_RECTANGLE} Find the diagonal"

    monkeypatch.setattr(referent_read, "continuation_for_turn", continued)
    ctx = _ctx(
        "Find the diagonal",
        live_read=_read(subject="maths", picture="none", follow="change"),
        recent_messages=_chat(_VECTORS, _RECTANGLE, "Find the diagonal"),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    await figure_turn.attach_figure(_state(ctx, "$d = 6.4$"))
    assert figure.asked == [("Find the diagonal", [_RECTANGLE])]


def test_a_short_earlier_line_is_not_taken_for_the_problem_s_start() -> None:
    users = ["5", _RECTANGLE, "Find the diagonal"]
    assert figure_turn.topic_lines(users, _RECTANGLE) == [_RECTANGLE, "Find the diagonal"]
    assert figure_turn.topic_lines(["hello"], "A square of side 3") == ["A square of side 3"]


async def test_a_solid_takes_the_place_of_the_plane_part_a_solve_drew(figure: _Figure) -> None:
    """The textbook's prism (b27): the solve drew the base triangle; the prism, the turn's one
    picture, takes its place."""
    figure.fence = _FENCE  # a cube
    base = {"type": "triangle_sides", "a": 6, "b": 8, "c": 10}
    verified = VerifiedMathBlock(text="", canonical_fence=base)
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"), verified_subject=verified)
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    reply = '**Answer**\n\n```geometry\n{"type":"triangle_sides","a":6,"b":8,"c":10}\n```'
    text = await figure_turn.attach_figure(_state(ctx, reply))
    assert text.count("```geometry") == 1 and text.endswith(_FENCE + "\n")


# A solve's plain shape beside the figure of the same question: a bare circle beside the
# chord's figure (Q2, Q3, Q5), a triangle labelled with its worked angles and area (Q7, Q21).
_SOLVER_SHAPES = (
    '```geometry\n{"type":"circle","radius":10.0,"unit":"cm","labels":{"area":"314.16 cm²"}}\n```',
    '```geometry\n{"type":"triangle_sides","a":13.0,"b":14.0,"c":15.0,"show_angle":true,'
    '"labels":{"angle_a":"53.1°","area":"84 cm²"}}\n```',
    '```geometry\n{"type":"parallelogram","base":6,"height":4,"side":5}\n```',
)


@pytest.mark.parametrize("shape", _SOLVER_SHAPES)
async def test_the_figure_takes_the_place_of_the_solve_s_plain_shape(
    figure: _Figure, shape: str
) -> None:
    """One geometry picture a turn: the figure, which labels only the question's values."""
    figure.fence = _FENCE.replace('"cube"', '"circle_chord"')
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    reply = f"**Answer**\n\n```answer\nx = 1\n```\n\n{shape}\n"
    text = await figure_turn.attach_figure(_state(ctx, reply))
    assert shape not in text
    assert text.count("```geometry") == 1 and text.endswith(figure.fence + "\n")
    assert "```answer\nx = 1\n```" in text


async def test_a_graph_leaves_the_solve_s_shape(figure: _Figure) -> None:
    """Only a geometry figure stands for a shape; a number line does not replace it."""
    figure.fence = '```graph\n{"type":"number_line","points":[1]}\n```'
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    reply = f"Here.\n\n{_SOLVER_SHAPES[0]}"
    assert await figure_turn.attach_figure(_state(ctx, reply)) == reply


def test_the_picture_joins_after_the_passes_that_strip_unverified_pictures() -> None:
    names = [finalize_pass.name for finalize_pass in FINALIZE_PASSES]
    assert names.index("figure") > names.index("math_fences")
    assert names.index("figure") > names.index("formula_charts")


@pytest.mark.wall_clock
async def test_a_read_still_running_at_finalize_waits_for_no_picture(figure: _Figure) -> None:
    async def slow() -> TurnDecision | None:
        await asyncio.sleep(5)
        return TurnDecision(live=False, think=False, subject="maths", picture="graph")

    read = asyncio.ensure_future(slow())
    ctx = _ctx(live_read=read)
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    started = asyncio.get_running_loop().time()
    assert await figure_turn.attach_figure(_state(ctx, "Done.")) == "Done."
    assert asyncio.get_running_loop().time() - started < 0.5
    read.cancel()


async def test_a_described_plot_keeps_the_figure_read_s_lettered_points(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ "Plot A(1, 2) and B(4, 8) and the line through them": the reply's checked plot draws
    the line, and the figure read's points graph keeps its letters beside it (2026-11-15
    review). A function graph of the figure read's still gives way to the plot."""
    import json

    from app.modules.chat.drawing_turn import ReplyDrawing
    from app.modules.math.drawing.build import drawn_fence
    from app.modules.math.figure.build import build_figure_fence

    line = "Plot A(1, 2) and B(4, 8) and the line through them."
    request = {
        "kind": "points",
        "points": [{"name": "A", "x": 1, "y": 2}, {"name": "B", "x": 4, "y": 8}],
    }
    points = build_figure_fence(json.dumps(request), [line])
    through = {"item": "line", "name": "L", "through": [["1", "2"], ["4", "8"]]}
    plot = drawn_fence(json.dumps({"kind": "plot", "items": [through]}), [line], "")
    assert points is not None and plot is not None and "A(1, 2)" in points
    stand_in = _Figure(points)
    monkeypatch.setattr(figure_turn, "subject_figure", lambda subject="math": stand_in)
    ctx = _ctx(line, live_read=_read(subject="maths", picture="graph"))
    ctx.drawing = ReplyDrawing("read", fences=[plot])
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, f"The slope is 2.\n\n{plot}\n"))
    assert plot in text and points in text


@pytest.mark.parametrize("picture", ["none", None])
async def test_a_maths_question_asking_for_no_picture_is_drawn_when_one_teaches(
    figure: _Figure, picture: str | None
) -> None:
    """The owner (2026-11-15): a student need not ask; a figure that helps teach is drawn."""
    line = "Find the area of a right triangle with legs 9 cm and 12 cm."
    ctx = _ctx(line, live_read=_read(subject="maths", picture=picture))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "**Answer**\n\n$54\\ cm^2$"))
    assert text.endswith(_FENCE + "\n")
    assert figure.modes == [False]


async def test_a_question_no_figure_helps_keeps_its_reply(figure: _Figure) -> None:
    figure.fence = None  # the teaching read said none: 15% of 80 has nothing to draw
    ctx = _ctx("What is 15% of 80?", live_read=_read(subject="maths", picture="none"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert await figure_turn.attach_figure(_state(ctx, "It is 12.")) == "It is 12."
    assert figure.modes == [False]


async def test_a_subject_turn_is_painted_or_photographed_only_when_its_read_asks() -> None:
    """The photo and painted-picture intercepts ask the read (``drawn_picture.read_picture``):
    any turn gets a painting or a photo only when the read asks for exactly that; "Draw the
    velocity-time graph" read as physics' graph is the app's to draw (PR #2486 review), "show
    me an animation of this motion" is no photo search (Grade 8 round), and a read that asks
    for nothing, or has no answer, gets neither (owner's chat, 2026-11-22)."""
    from app.modules.chat.drawn_picture import read_picture

    def read(**fields: str) -> asyncio.Task[TurnDecision | None]:
        return cast("asyncio.Task[TurnDecision | None]", _read(**fields))

    assert await read_picture(read(subject="maths", picture="diagram")) is None
    assert await read_picture(read(subject="physics", picture="graph")) is None
    assert await read_picture(read(subject="physics", picture="image")) == "image"
    assert await read_picture(read(subject="chemistry", picture="photo")) == "photo"
    assert await read_picture(read(subject="everyday", picture="photo")) == "photo"
    assert await read_picture(read(subject="everyday", picture="none")) is None
    assert await read_picture(None) is None


async def test_a_chemistry_question_asking_for_nothing_gets_its_compound_s_structure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stand_in = _Figure("```smiles\nibuprofen\nCC(C)CC1=CC=C(C=C1)C(C)C(=O)O\n```")
    subjects: list[str] = []

    def chosen(subject: str = "math") -> _Figure:
        subjects.append(subject)
        return stand_in

    monkeypatch.setattr(figure_turn, "subject_figure", chosen)
    ctx = _ctx("What is ibuprofen?", live_read=_read(subject="chemistry", picture="none"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "Ibuprofen is a painkiller."))
    assert text.startswith("Ibuprofen is a painkiller.") and "```smiles\nibuprofen" in text
    assert stand_in.modes == [False] and "chemistry" in subjects


async def test_a_chemistry_request_to_see_a_molecule_its_solve_drew_reads_none() -> None:
    ctx = _ctx(
        "Draw caffeine.",
        live_read=_read(subject="chemistry", picture="molecule"),
        verified_subject=_chemistry_solve("CN1C=NC2=C1C(=O)N(C(=O)N2C)C"),
    )
    assert figure_turn.start_figure(_settings(), ctx) is None


async def test_a_fresh_request_to_see_a_molecule_no_solve_drew_is_drawn_asked(
    figure: _Figure,
) -> None:
    """ "Draw the structure of 2,3-dimethylbutane": no solve draws it, so chemistry's figure
    does, asked (chemistry round, 2026-12-02: "I couldn't draw this molecule.")."""
    line = "Draw the structure of 2,3-dimethylbutane."
    ctx = _ctx(line, live_read=_read(subject="chemistry", picture="molecule"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "It is a branched hexane."))
    assert text.endswith(_FENCE + "\n")
    assert figure.modes == [True]


_KCLO3 = "how many grams of kclo3 do i need to make 3.2 g of o2"


async def test_a_request_to_see_a_molecule_no_solve_drew_is_drawn_asked(
    figure: _Figure, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ "can u show me a picture" after a mass of KClO3: no solve draws on the follow-up, so
    chemistry's figure draws the compound the chat is about, asked (QA round, 2026-11-22:
    "I couldn't draw this molecule." on 15 of 18 such requests)."""
    from app.modules.chat.decision import referent_read

    async def named(*_: Any, **__: Any) -> referent_read.Referent:
        return referent_read.Referent(_KCLO3)

    monkeypatch.setattr(referent_read, "referent_for_turn", named)
    line = "can u show me a picture"
    ctx = _ctx(
        line,
        live_read=_read(subject="chemistry", picture="molecule", follow="draw"),
        recent_messages=_chat(_KCLO3, line),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "It shows K+ and the chlorate ion."))
    assert text.endswith(_FENCE + "\n")
    assert figure.asked == [(line, [_KCLO3])] and figure.modes == [True]


@pytest.mark.parametrize(
    ("fields", "shows"),
    [
        ({"subject": "physics", "picture": "diagram", "follow": "draw"}, True),
        ({"subject": "maths", "picture": "none", "follow": "draw"}, True),
        ({"subject": "chemistry", "picture": "photo", "follow": "draw"}, False),
        ({"subject": "everyday", "picture": "image", "follow": "draw"}, False),
        # An everyday "draw it" (a plan's flowchart) is no problem's picture (review).
        ({"subject": "everyday", "picture": "diagram", "follow": "draw"}, False),
        ({"subject": "physics", "picture": "none", "follow": "explain"}, False),
    ],
)
async def test_the_read_alone_says_a_line_asks_to_see_what_the_chat_is_about(
    fields: dict[str, str], shows: bool
) -> None:
    from app.core import readings

    readings.begin_turn()
    decision = TurnDecision.model_validate({"live": False, "think": False, **fields})
    read = asyncio.ensure_future(_answered(decision))
    readings.keep_for_turn(readings.LIVE_READ, read)
    assert await figure_turn.read_shows_it(_settings()) is shows


async def test_no_read_says_no_line_asks_to_see_it() -> None:
    from app.core import readings

    readings.begin_turn()
    assert await figure_turn.read_shows_it(_settings()) is False


async def _answered(decision: TurnDecision) -> TurnDecision:
    return decision


def _chemistry_solve(smiles: str = "") -> Any:
    """A chemistry solve; ``smiles`` set when it drew the compound."""
    return SimpleNamespace(subject="chemistry", result=SimpleNamespace(structure_smiles=smiles))


async def test_a_chemistry_solve_with_no_structure_still_gets_its_compound_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A molar-mass question is solved with no picture: its compound's structure is
    drawn, asked of chemistry's figure alone (maths' took any peer's block as a picture)."""
    stand_in = _Figure("```smiles\nglucose\nOCC1OC(O)C(O)C(O)C1O\n```")
    chemistry = figure_turn.subject_figure("chemistry")
    assert chemistry is not None
    monkeypatch.setattr(chemistry, "draw", stand_in.draw)
    line = "What is the molar mass of glucose?"
    ctx = _ctx(line, live_read=_read(subject="chemistry", picture="none"))
    ctx.verified_subject = _chemistry_solve()
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    text = await figure_turn.attach_figure(_state(ctx, "It is 180.16 g/mol."))
    assert "```smiles\nglucose" in text and stand_in.modes == [False]


async def test_a_solve_that_draws_its_own_picture_reads_none() -> None:
    verified = _chemistry_solve("CN1C=NC2=C1C(=O)N(C(=O)N2C)C")
    ctx = _ctx(live_read=_read(subject="chemistry", picture="none"), verified_subject=verified)
    assert figure_turn.start_figure(_settings(), ctx) is None


_SCENE = '```simulation\n{"type":"free_body"}\n```'
_GRAPH = '```graph\n{"type":"trajectory","title":"v–t","points":[[0,0],[1,2]]}\n```'
_SOLVED_SCENE = VerifiedPhysicsBlock(text="", canonical_fence={"type": "free_body"})


async def test_a_physics_solve_s_scene_gets_no_picture_unasked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A physics solve that drew its scene, on a message that asks to see nothing: no read,
    no second picture."""
    stand_in = _Figure(_SCENE)
    physics = figure_turn.subject_figure("physics")
    assert physics is not None
    monkeypatch.setattr(physics, "draw", stand_in.draw)
    ctx = _ctx(live_read=_read(subject="physics", picture="none"), verified_subject=_SOLVED_SCENE)
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    reply = f"It slides at 3.21 m/s².\n\n{_SCENE}\n"
    assert await figure_turn.attach_figure(_state(ctx, reply)) == reply
    assert stand_in.modes == []


async def test_a_physics_solve_s_scene_gets_the_graphs_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A block's slide, solved and drawn, asked for with its v-t graph (live, 2026-11-27: the
    solve's scene stood and the graph asked for was drawn by no one): the read's graph is
    added and its second scene left out."""
    stand_in = _Figure(f"{_SCENE}\n\n{_GRAPH}")
    physics = figure_turn.subject_figure("physics")
    assert physics is not None
    monkeypatch.setattr(physics, "draw", stand_in.draw)
    solved = '```simulation\n{"type":"incline","arrow_labels":{"gravity":"mg = 49 N"}}\n```'
    line = "Draw its free-body diagram and plot its velocity-time graph for 4 s."
    ctx = _ctx(
        line,
        live_read=_read(subject="physics", picture="diagram"),
        verified_subject=_SOLVED_SCENE,
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    text = await figure_turn.attach_figure(_state(ctx, f"It slides.\n\n{solved}\n"))
    assert text.count("```simulation") == 1 and solved in text
    assert text.rstrip().endswith(_GRAPH) and stand_in.modes == [True]


@pytest.mark.parametrize(
    ("line", "picture"),
    [
        ("Draw the free-body diagram of a 5 kg block on a 30° incline, μ = 0.2.", "diagram"),
        ("Draw it", "diagram"),
    ],
)
async def test_a_physics_solve_s_scene_that_covers_the_ask_reads_nothing(
    monkeypatch: pytest.MonkeyPatch, line: str, picture: str
) -> None:
    """The solve drew the scene asked for: no figure read, no wait, no second scene (review
    of #2613)."""
    stand_in = _Figure(_SCENE)
    physics = figure_turn.subject_figure("physics")
    assert physics is not None
    monkeypatch.setattr(physics, "draw", stand_in.draw)
    read = _read(subject="physics", picture=picture)
    ctx = _ctx(line, live_read=read, verified_subject=_SOLVED_SCENE)
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    reply = f"It slides.\n\n{_SCENE}\n"
    assert await figure_turn.attach_figure(_state(ctx, reply)) == reply
    assert stand_in.modes == []


async def test_a_physics_solve_that_drew_its_graph_too_starts_no_figure() -> None:
    graphed = VerifiedPhysicsBlock(
        text="",
        canonical_fence={"type": "free_body"},
        canonical_fences=[{"type": "trajectory"}],
    )
    ctx = _ctx(live_read=_read(subject="physics", picture="graph"), verified_subject=graphed)
    assert figure_turn.start_figure(_settings(), ctx) is None


async def test_a_physics_scene_goes_above_the_graphs_the_reply_ends_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reply drew the motion's graphs itself and the read drew the free-body diagram: the
    diagram of the situation comes first, then the graphs of its motion."""
    stand_in = _Figure(_SCENE)
    physics = figure_turn.subject_figure("physics")
    assert physics is not None
    monkeypatch.setattr(physics, "draw", stand_in.draw)
    ctx = _ctx(live_read=_read(subject="physics", picture="diagram"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, f"The masses move.\n\n{_GRAPH}\n"))
    assert text.index("```simulation") < text.index("```graph")
    assert text.startswith("The masses move.")


async def test_a_physics_solve_that_drew_nothing_gets_the_read_s_picture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A work done or a moment solved as arithmetic draws no scene of its own: the
    question's picture is still the figure read's, and a reply that holds a scene gets none."""
    stand_in = _Figure(_SCENE)
    physics = figure_turn.subject_figure("physics")
    assert physics is not None
    monkeypatch.setattr(physics, "draw", stand_in.draw)
    ctx = _ctx(live_read=_read(subject="physics", picture="none"))
    # A real solve: its answer card in its canonical fence, which is no picture (review).
    ctx.verified_subject = VerifiedPhysicsBlock(
        text="W = 40 J", canonical_answer="40 J", canonical_fence={"type": "answer"}
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    text = await figure_turn.attach_figure(_state(ctx, "It is 40 J."))
    assert text.endswith(_SCENE + "\n") and stand_in.modes == [False]
    held = f"It is 40 J.\n\n{_SCENE}\n"
    assert await figure_turn.attach_figure(_state(ctx, held)) == held


async def test_a_flowchart_the_user_asked_for_stays_beside_the_physics_picture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ "... make a mermaid flowchart of how to find a": the forces picture is added and the
    flowchart asked for stays (review of #2603)."""
    stand_in = _Figure(_SCENE)
    physics = figure_turn.subject_figure("physics")
    assert physics is not None
    monkeypatch.setattr(physics, "draw", stand_in.draw)
    line = "A 5 kg box is pushed with 10 N on a table. Make a mermaid flowchart of how to find a."
    flowchart = "```mermaid\ngraph TD\nA[F] --> B[a = F/m]\n```"
    ctx = _ctx(line, live_read=_read(subject="physics", picture="none"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, f"Here.\n\n{flowchart}"))
    assert flowchart in text and _SCENE in text


async def test_a_chemistry_solve_gets_no_maths_figure(figure: _Figure) -> None:
    ctx = _ctx(live_read=_read(subject="maths", picture="diagram"))
    ctx.verified_subject = _chemistry_solve()
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert await figure_turn.attach_figure(_state(ctx, "Here.")) == "Here."
    assert figure.modes == []


_BARE_RECTANGLE = (
    "```geometry\n"
    '{"type":"figure","shape":"rectangle","points":[{"name":"_0","x":0,"y":0},'
    '{"name":"_1","x":3,"y":0}],"segments":[{"a":"_0","b":"_1"}]}\n```'
)
_LABELLED_RECTANGLE = (
    "```geometry\n"
    '{"type":"figure","shape":"rectangle","points":[{"name":"A","x":0,"y":0},'
    '{"name":"B","x":8,"y":0}],"segments":[{"a":"A","b":"B","label":"8 cm"}]}\n```'
)
_BARE_CIRCLE = (
    "```geometry\n"
    '{"type":"figure","shape":"circle_parts","points":[{"name":"_0","x":0,"y":0}],'
    '"arcs":[{"center":"_0","rx":3,"ry":3}]}\n```'
)


def test_a_picture_shows_a_value_only_when_a_label_holds_a_number() -> None:
    """A reply's described picture with no value gives way to the figure with them (live,
    2026-11-21: a bare 3-by-2 rectangle stood over the 8 by 6 with its diagonals)."""
    assert not figure_turn._shows_a_value(_BARE_RECTANGLE)
    assert figure_turn._shows_a_value(_LABELLED_RECTANGLE)
    old = '```geometry\n{"type":"rectangle","labels":{"width":"6 cm"}}\n```'
    assert figure_turn._shows_a_value(old)


def test_a_picture_names_something_by_a_label_or_a_lettered_point() -> None:
    """An unasked picture that names nothing is left out (live, 2026-11-21: "What is the
    formula for the area of a circle?" got a bare circle)."""
    assert not figure_turn._names_anything(_BARE_CIRCLE)
    assert figure_turn._names_anything(_LABELLED_RECTANGLE)
    lettered = _BARE_CIRCLE.replace('"name":"_0"', '"name":"O","show":true')
    assert figure_turn._names_anything(lettered)
    # A triangle's vertices kept unlettered name nothing (a review, 2026-11-21).
    hidden = _BARE_CIRCLE.replace('"name":"_0"', '"name":"A"')
    assert not figure_turn._names_anything(hidden)


_CIRCLE_AREA = "What is the formula for the area of a circle?"


@pytest.mark.parametrize(
    ("fence", "problem", "kept"),
    [
        (_BARE_RECTANGLE, "i bought 7 notebooks, $2 each, and paid w a $20 bill", False),
        (_LABELLED_RECTANGLE, "i bought 7 notebooks, $2 each, and paid w a $20 bill", True),
        # A problem that states no number: its bare shape is its picture (review).
        (_BARE_CIRCLE, _CIRCLE_AREA, True),
    ],
)
async def test_a_picture_of_the_chat_s_problem_that_names_nothing_is_left_out(
    monkeypatch: pytest.MonkeyPatch, fence: str, problem: str, kept: bool
) -> None:
    """ "can u show me a picture" after 7 notebooks at $2 each got a bare rectangle (QA
    round, 2026-11-22): asked by the read alone, a figure of a problem that states numbers
    must name something of it."""
    from app.modules.chat.decision import referent_read

    async def named(*_: Any, **__: Any) -> referent_read.Referent:
        return referent_read.Referent(problem)

    stand_in = _Figure(fence)
    monkeypatch.setattr(figure_turn, "subject_figure", lambda *_: stand_in)
    monkeypatch.setattr(referent_read, "referent_for_turn", named)
    line = "can u show me a picture"
    ctx = _ctx(
        line,
        live_read=_read(subject="maths", picture="diagram", follow="draw"),
        recent_messages=_chat(problem, line),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "It is about that problem."))
    assert (fence in text) is kept


def test_a_named_problem_four_messages_back_keeps_its_follow_ups() -> None:
    """A review (2026-11-21): the earlier lines stopped at three, so "draw it" after a
    rectangle and three follow-ups found no start and lost "the diagonal" and the rest."""
    lines = [
        "A rectangle is 8 cm by 6 cm. Find its area.",
        "Find the diagonal",
        "and its perimeter",
        "and its angles",
    ]
    recent = [SimpleNamespace(role="user", content=text) for text in [*lines, "draw it"]]
    newest_first = figure_turn.earlier_user_lines(recent, "draw it", most=6)
    assert len(figure_turn.earlier_user_lines(recent, "draw it")) == 3
    users = list(reversed(newest_first))
    assert figure_turn.topic_lines(users, lines[0]) == lines


@pytest.mark.asyncio
async def test_the_prep_leaves_a_shape_to_the_figure_only_when_the_read_wants_one() -> None:
    """A review (2026-11-21): a read that came back empty still took "draw it" of a shape
    from maths, and neither drew it. No read, an empty one or a late one: maths keeps it."""
    from app.core import readings

    settings = Settings(live_read_wait_seconds=0.05)
    readings.begin_turn()
    assert not await figure_turn.will_draw(settings)

    async def empty() -> None:
        return None

    readings.keep_for_turn(readings.LIVE_READ, asyncio.ensure_future(empty()))
    assert not await figure_turn.will_draw(settings)

    async def late() -> None:
        await asyncio.sleep(5)

    task = asyncio.ensure_future(late())
    readings.keep_for_turn(readings.LIVE_READ, task)
    assert not await figure_turn.will_draw(settings)
    task.cancel()


async def test_no_teaching_figure_is_wanted_with_teaching_figures_off() -> None:
    """Off, a shape the prep left to the figure was drawn by no one (review)."""
    from app.core import readings

    readings.begin_turn()
    decision = TurnDecision.model_validate(
        {"live": False, "think": False, "subject": "maths", "picture": "none", "follow": "draw"}
    )
    read = asyncio.ensure_future(_answered(decision))
    readings.keep_for_turn(readings.LIVE_READ, read)
    assert await figure_turn.will_draw(_settings())
    assert not await figure_turn.will_draw(_settings(teaching_figures_enabled=False))


_KICK_CARD = (
    "Here's one to try with the same skills.\n\n### Your turn\n\n```quiz\n"
    '{"label": "Exercise 2", "question": "A ball is kicked at 25 m/s at 40° above the '
    'horizontal on level ground. Find the time of flight, the maximum height and the range.", '
    '"options": ["3.28 s, 13.2 m, 62.7 m", "3.28 s, 6.6 m, 30.7 m"], "answer": 0, '
    '"explanation": "..."}\n```'
)
_LAUNCH = "A ball is launched at 20 m/s at 35° above level ground. Find its range."


@pytest.mark.parametrize(
    ("line", "follow"),
    [
        ("i got 3.28 s, 13.16 m and 62.7 m for the range. none of the options match?", "answer"),
        ("for the exercise i get 5.18 m/s², 9.81 x 0.5279. thats not one of the options", "answer"),
        ("why is the range 62.7 m and not 61.3?", "explain"),
        # Review of #2791: a pick of the card's options poses the card's numbers, not a
        # problem of its own; so does any follow but a new practice problem or a change.
        ("the first one? 3.28 s, 13.2 m, 62.7 m", "pick"),
        ("so 3.28 s and 62.7 m? what about the height", "more"),
        ("solve it for 3.28 s and 62.7 m?", "solve"),
    ],
)
async def test_a_message_about_a_practice_card_gets_no_earlier_problem_s_picture(
    figure: _Figure, line: str, follow: str
) -> None:
    """STEM round, 2026-12-03 (p-a#10, #33): a student's answer to a practice card got the
    picture of their own earlier problem (a 35° launch under a 40° kick, a 25° slope under a
    40° one); the card's problem is the reply's, which the figure never reads."""
    recent = [
        SimpleNamespace(role="user", content=_LAUNCH),
        SimpleNamespace(role="assistant", content="R = 38.32 m. Want to try a similar problem?"),
        SimpleNamespace(role="user", content="yes"),
        SimpleNamespace(role="assistant", content=_KICK_CARD),
        SimpleNamespace(role="user", content=line),
    ]
    ctx = _ctx(
        line,
        live_read=_read(subject="physics", picture="none", follow=follow),
        recent_messages=recent,
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert await figure_turn.attach_figure(_state(ctx, "Reply.")) == "Reply."
    assert figure.asked == []


_RECTANGLE_PROBLEM = "A rectangle is 4 cm by 6 cm. Find its diagonal and draw it."


@pytest.mark.parametrize(
    ("question", "subject", "picture", "follow", "solved"),
    [
        ("A 2 kg box is pulled along a floor by a 10 N rope. Find its acceleration.",
         "physics", "none", "none", False),
        # Review of #2791: a new problem the server solved, which the read took for practice
        # or for a change of the card's: it poses a problem of its own.
        (_RECTANGLE_PROBLEM, "maths", "diagram", "practice", True),
        (_RECTANGLE_PROBLEM, "maths", "diagram", "change", True),
    ],
)  # fmt: skip
async def test_a_new_problem_after_a_practice_card_gets_its_picture(
    figure: _Figure, question: str, subject: str, picture: str, follow: str, solved: bool
) -> None:
    recent = [
        SimpleNamespace(role="user", content="yes"),
        SimpleNamespace(role="assistant", content=_KICK_CARD),
        SimpleNamespace(role="user", content=question),
    ]
    ctx = _ctx(
        question,
        live_read=_read(subject=subject, picture=picture, follow=follow),
        recent_messages=recent,
        verified_subject=VerifiedMathBlock(text="d = 7.21 cm") if solved else None,
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "Reply."))
    assert text.endswith(_FENCE + "\n") and [asked for asked, _ in figure.asked] == [question]


@pytest.mark.parametrize(
    "line",
    [
        # Review of #2791, round 3: the card's answer and a request for the next one.
        "got 3.28 s and 62.7 m, next one?",
        # A problem no solve answered, after a card, the read took for the next practice
        # problem: the earlier problem's picture would be the card's old values.
        "A ball is launched at 15 m/s at 50° above level ground. Find its range and draw its path.",
    ],
)
async def test_an_unsolved_line_the_read_takes_for_practice_after_a_card_draws_nothing(
    figure: _Figure, line: str
) -> None:
    recent = [
        SimpleNamespace(role="user", content=_LAUNCH),
        SimpleNamespace(role="assistant", content="R = 38.32 m. Want to try a similar problem?"),
        SimpleNamespace(role="user", content="yes"),
        SimpleNamespace(role="assistant", content=_KICK_CARD),
        SimpleNamespace(role="user", content=line),
    ]
    ctx = _ctx(
        line,
        live_read=_read(subject="physics", picture="diagram", follow="practice"),
        recent_messages=recent,
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert await figure_turn.attach_figure(_state(ctx, "Reply.")) == "Reply."
    assert figure.asked == []


_REDONE = uuid4()


async def test_a_regenerated_answer_to_a_card_reads_the_reply_before_the_redone_one(
    figure: _Figure,
) -> None:
    """Review of #2791: a regenerate's window ends on the reply it redoes, which sets no
    card; the card the message answers is the reply before it."""
    line = "i got 3.28 s, 13.16 m and 62.7 m for the range. none of the options match?"
    recent = [
        SimpleNamespace(role="user", content=_LAUNCH),
        SimpleNamespace(role="assistant", content="R = 38.32 m. Want to try a similar problem?"),
        SimpleNamespace(role="user", content="yes"),
        SimpleNamespace(role="assistant", content=_KICK_CARD),
        SimpleNamespace(role="user", content=line),
        SimpleNamespace(role="assistant", content="Close! The range is right.", id=_REDONE),
    ]
    ctx = _ctx(
        line,
        live_read=_read(subject="physics", picture="none", follow="answer"),
        recent_messages=recent,
        regenerate_backup=SimpleNamespace(message_id=_REDONE),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert await figure_turn.attach_figure(_state(ctx, "Reply.")) == "Reply."
    assert figure.asked == []


async def test_a_redone_reply_s_card_takes_no_picture_from_the_next_question(
    figure: _Figure,
) -> None:
    """Review of #2791: the reply a regenerate redoes set a card, the one before it none; the
    message is no answer to a card and keeps its picture."""
    question = "why does a ball thrown straight up slow down?"
    recent = [
        SimpleNamespace(role="user", content=_LAUNCH),
        SimpleNamespace(role="assistant", content="R = 38.32 m."),
        SimpleNamespace(role="user", content=question),
        SimpleNamespace(role="assistant", content=_KICK_CARD, id=_REDONE),
    ]
    ctx = _ctx(
        question,
        live_read=_read(subject="physics", picture="none", follow="explain"),
        recent_messages=recent,
        regenerate_backup=SimpleNamespace(message_id=_REDONE),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "Reply."))
    assert text.endswith(_FENCE + "\n") and [asked for asked, _ in figure.asked] == [question]


_POSED = "Now try one yourself: solve $5x - 3 = 2x + 9$. What do you get?"


@pytest.mark.asyncio
@pytest.mark.parametrize(("last", "drawn"), [(_POSED, False), ("Glad that helped.", True)])
async def test_an_answer_to_the_reply_s_question_draws_no_teaching_figure(
    figure: _Figure, last: str, drawn: bool
) -> None:
    """Review of #2896: the turn's own wiring (``start_figure``, ``attach_figure``) reads the
    reply before the line. "x = 4" answering the question the reply set is the student's to
    check, never drawn; after a reply that asked nothing it is a line of its own."""
    line = "x = 4"
    ctx = _ctx(
        line,
        live_read=_read(subject="maths", picture="none", follow="answer"),
        recent_messages=[
            SimpleNamespace(role="assistant", content=last),
            SimpleNamespace(role="user", content=line),
        ],
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "Reply."))
    assert (_FENCE in text) is drawn


@pytest.mark.asyncio
async def test_a_pick_of_a_listed_problem_keeps_its_teaching_figure(figure: _Figure) -> None:
    """Review of #2896: a pick is the student's answer only after a card; "the circle", picked
    from problems the reply listed, is the problem to teach and draw."""
    last = (
        "I can find the area of a triangle with base $6$ and height $4$, or a circle of "
        "radius $3$. Which one?"
    )
    line = "the circle"
    ctx = _ctx(
        line,
        live_read=_read(subject="maths", picture="none", follow="pick"),
        recent_messages=[
            SimpleNamespace(role="assistant", content=last),
            SimpleNamespace(role="user", content=line),
        ],
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "Reply."))
    assert _FENCE in text


async def test_figure_turn_a_change_draws_only_the_rewritten_problem(figure: _Figure) -> None:
    """A line that changes the problem ("double the horizontal speed") read with the earlier
    lines drew the old values (QA, 2026-12-17): only the server's rewrite is drawn."""
    line = "If I double just the horizontal speed?"
    change = {"subject": "physics", "picture": "none", "follow": "change"}
    ctx = _ctx(line, live_read=_read(**change))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert await figure_turn.attach_figure(_state(ctx, "Reply.")) == "Reply."
    assert figure.asked == []
    rewritten = "A ball rolls off a 5 m table at 6 m/s. How far does it land?"
    ctx = _ctx(line, live_read=_read(**change), followup_problem=rewritten)
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    await figure_turn.attach_figure(_state(ctx, "Reply."))
    assert figure.asked == [(rewritten, [])]


async def test_figure_turn_a_figure_of_values_the_reply_does_not_use_is_left_out(
    figure: _Figure,
) -> None:
    ctx = _ctx(
        "Could we check that with Pythagoras anyway?",
        live_read=_read(subject="maths", picture="diagram"),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    reply = "$c^2 = 6^2 + 8^2$  \n$c = 10\\,\\mathrm{cm}$ for legs of 6 cm and 8 cm."
    assert await figure_turn.attach_figure(_state(ctx, reply)) == reply


async def test_a_figure_is_held_to_the_lines_it_was_drawn_from(
    figure: _Figure, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review of #3109: "Find the diagonal" after "A rectangle is 4 cm by 5 cm" draws the
    rectangle's own 4 and 5 cm, which the reply's 6.40 cm diagonal never says again."""
    figure.fence = (
        '```geometry\n{"type":"figure","shape":"rectangle","segments":'
        '[{"a":"A","b":"B","label":"4 cm"},{"a":"B","b":"C","label":"5 cm"}]}\n```'
    )

    async def topic(*_: Any) -> tuple[list[str], bool]:
        return ["A rectangle is 4 cm by 5 cm."], True

    monkeypatch.setattr(figure_turn, "_topic", topic)
    ctx = _ctx("Find the diagonal", live_read=_read(subject="maths", picture="diagram"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    reply = "$d = \\sqrt{4^2 + 5^2} \\approx 6.40$ cm"
    text = await figure_turn.attach_figure(_state(ctx, reply))
    assert figure.fence in text


def test_a_follow_up_said_again_after_a_new_problem_ends_the_first_problem() -> None:
    """Review of #3120, round 2: the same follow-up after a new problem took that problem's
    lines into the first one's."""
    decay = "a radioactive sample of 80 g has a half-life of 8 days"
    ask = "how much is left after 24 days?"
    ball = "a ball is thrown up at 20 m/s"
    users = [decay, ask, ball, ask]
    assert figure_turn.topic_lines(users, decay, last=ask) == [decay, ask]


async def test_physics_can_teach_a_concept_without_a_calculation(figure: _Figure) -> None:
    ctx = _ctx(
        "Why do the current and coil behave differently?",
        live_read=_read(subject="physics", picture="none", work=False),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    text = await figure_turn.attach_figure(_state(ctx, "Reply."))
    assert text.endswith(_FENCE + "\n") and figure.modes == [False]


@pytest.mark.usefixtures("thread_sympy_executor")
async def test_measured_lists_can_teach_with_a_plot_on_a_maths_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.physics.scene_drawing import figure_read
    from app.modules.physics.scene_drawing.lab_plot import FIT_CONTRACT

    async def select_axes(
        settings: Settings, question: str, earlier: Any, instruction: str
    ) -> list[dict[str, str]]:
        assert instruction == FIT_CONTRACT
        return [dict(kind="fit", x="Time", y="Position", x_unit="s", y_unit="m")]

    monkeypatch.setattr(figure_read, "_read_blocks", select_axes)
    line = "Time (s): 1,2,3,4. Position (metres): 5,7,9,11. What's the gradient?"
    ctx = _ctx(line, live_read=_read(subject="maths", work=True, picture="none"))
    settings = _settings(teaching_figures_enabled=True)
    ctx.figure = figure_turn.start_figure(settings, ctx)
    assert ctx.figure is not None
    await asyncio.wait([ctx.figure], timeout=5)
    text = await figure_turn.attach_figure(_state(ctx, "It is 2 m/s.", settings))
    assert "Position (m) against Time (s), 4 observations. Slope 2, intercept 3" in text


async def test_non_fit_math_picture_still_gets_its_own_reader(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    maths, plots = _Figure(), _Figure(None)
    monkeypatch.setattr(
        figure_turn, "subject_figure", lambda subject="math": maths if subject == "math" else plots
    )
    line = "x: 1,2,3. y: 1,4,9. Graph the quadratic through my points."
    ctx = _ctx(line, live_read=_read(subject="maths", picture="graph"))
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    assert await ctx.figure == _FENCE
    assert plots.asked == maths.asked == [(line, [])]


@pytest.mark.usefixtures("thread_sympy_executor")
@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (r"0.48\,\mathrm{cm/N}", "Extensions (cm) against Loads (N), 4 observations. Slope 0.48"),
        (
            r"0.48\,\mathrm{cm}\,\mathrm{N}^{-1}",
            "Extensions (cm) against Loads (N), 4 observations. Slope 0.48",
        ),
        (r"0.48\,\mathrm{cm·N⁻¹}", "Extensions (cm) against Loads (N), 4 observations. Slope 0.48"),
        (r"0.0048\,\mathrm{m/N}", "Extensions (cm) against Loads (N), 4 observations. Slope 0.48"),
        (r"0.48\mathrm{cm/N}", "Extensions (cm) against Loads (N), 4 observations. Slope 0.48"),
        (r".48\mathrm{cm/N}", "Extensions (cm) against Loads (N), 4 observations. Slope 0.48"),
        (r"2.06\ \text{N/cm}", "Loads (N) against Extensions (cm), 4 observations. Slope 2.0645"),
    ],
)
@pytest.mark.parametrize("card", [True, False])
async def test_plot_uses_the_answer_card_axes(
    monkeypatch: pytest.MonkeyPatch, answer: str, expected: str, card: bool
) -> None:
    from app.modules.physics.scene_drawing import figure_read

    async def select_axes(*args: Any, **kwargs: Any) -> list[dict[str, str]]:
        return [dict(kind="fit", x="Extensions", y="Loads", x_unit="cm", y_unit="N")]

    monkeypatch.setattr(figure_read, "_read_blocks", select_axes)
    line = "Extensions (cm): 1.1,2.0,3.2,3.9. Loads (N): 2,4,6,8. What's my gradient?"
    ctx = _ctx(line, live_read=_read(subject="physics", work=True, picture="none"))
    settings = _settings(teaching_figures_enabled=True)
    ctx.figure = figure_turn.start_figure(settings, ctx)
    assert ctx.figure is not None
    await asyncio.wait([ctx.figure], timeout=5)
    body = f"Both N/cm and cm/N are possible.\n\n```answer\nverified: false\nm = {answer}\n```"
    if not card:
        body = f"**Answer**\n\n$m = {answer}$\n$c = 0.15\\,\\mathrm{{cm}}$\n\nThe other direction is different."
    axes = ("load", "extension") if expected.startswith("Extensions") else ("extension", "load")
    rows = [
        {"load": 2, "extension": 1.1},
        {"load": 4, "extension": 2.0},
        {"load": 6, "extension": 3.2},
        {"load": 8, "extension": 3.9},
    ]
    encoding: dict[str, Any] = {"x": {"field": axes[0]}, "y": {"field": axes[1]}}
    chart = {"mark": "point", "data": {"values": rows}, "encoding": encoding}
    duplicate = f"```chart\n{json.dumps(chart)}\n```"
    encoding["x"] = {"field": axes[0], "scale": {"type": "log"}}
    logarithmic = f"```chart\n{json.dumps(chart)}\n```"
    reply = f"{body}\n\n{duplicate}\n\n{logarithmic}"
    text = await figure_turn.attach_figure(_state(ctx, reply, settings))
    assert expected in text
    assert duplicate not in text and logarithmic in text


@pytest.mark.usefixtures("thread_sympy_executor")
@pytest.mark.parametrize("subject", ["maths", "physics"])
@pytest.mark.parametrize("resolved", [True, False])
async def test_a_requested_plot_uses_only_resolved_history(
    monkeypatch: pytest.MonkeyPatch, resolved: bool, subject: str
) -> None:
    from app.modules.chat.decision import referent_read
    from app.modules.physics.scene_drawing import figure_read

    source = "Time (s): 1,2,3,4. Force (N): 2,4,6,8."
    line = "Plot that data"

    async def named(*args: Any, **kwargs: Any) -> referent_read.Referent | None:
        return referent_read.Referent(source) if resolved else None

    async def select_axes(*args: Any, **kwargs: Any) -> list[dict[str, str]]:
        return [dict(kind="fit", x="Time", y="Force", x_unit="s", y_unit="N")]

    monkeypatch.setattr(referent_read, "referent_for_turn", named)
    monkeypatch.setattr(figure_read, "read_physics_picture", select_axes)
    ctx = _ctx(
        line,
        live_read=_read(subject=subject, picture="graph", follow="draw"),
        recent_messages=_chat("Earlier exercise", source, line),
    )
    ctx.figure = figure_turn.start_figure(_settings(), ctx)
    assert ctx.figure is not None
    picture = await ctx.figure
    rows = [{"t": t, "f": t * 2} for t in range(1, 5)]
    encoding = {"x": {"field": "t"}, "y": {"field": "f"}}
    spec = {"data": {"values": rows}, "layer": [{"mark": "point", "encoding": encoding}]}
    chart = f"```chart\n{json.dumps(spec)}\n```"
    other = chart.replace('"f": 8', '"f": 9')
    body = f"{chart}\n\nTwo charts.\n\n{other}"
    text = await figure_turn.attach_figure(_state(ctx, body))
    if resolved:
        assert picture and "Slope 2," in picture
        assert chart not in text and other in text and "Slope 2," in text
    else:
        assert picture is None
        assert text == body
