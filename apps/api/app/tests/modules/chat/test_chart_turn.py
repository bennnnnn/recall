"""A chart of the user's own numbers is drawn by the server beside the reply and put in its
place (owner decision, 2026-11-13): the model's Vega spec carried numbers nobody checked."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.orm import User
from app.modules.charts import read as chart_read
from app.modules.charts.request import ChartPoint, ChartRequest
from app.modules.chat import chart_turn
from app.modules.chat.chart_turn import attach_chart, start_chart
from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES, FinalizeState
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.tests.modules.chat.chat_test_support import turn_deps

_LINE = "Make a bar chart of my spending: rent 1200, food 400, transport 150"
_MODEL_CHART = (
    '```chart\n{"data":{"values":[{"item":"rent","amount":1300},{"item":"food","amount":400}]},'
    '"mark":"bar","encoding":{"x":{"field":"amount","type":"quantitative"},'
    '"y":{"field":"item","type":"nominal"}}}\n```'
)
_READING = ChartRequest(
    kind="bar",
    points=[
        ChartPoint(label="rent", value="1200"),
        ChartPoint(label="food", value="400"),
        ChartPoint(label="transport", value="150"),
    ],
)


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def _ctx(line: str = _LINE, **fields: Any) -> StreamContext:
    user = User(id=uuid4(), name="Bini", plan="pro", locale="en")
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


def _drawn() -> str:
    fence = chart_read.chart_from_request(_READING, _LINE)
    assert fence is not None
    return fence


async def _done(value: str | None) -> str | None:
    return value


@pytest.mark.asyncio
async def test_the_servers_chart_takes_the_model_charts_place() -> None:
    ctx = _ctx(chart=asyncio.ensure_future(_done(_drawn())))
    text = await attach_chart(_state(ctx, f"Here it is:\n\n{_MODEL_CHART}\n\nRent is the most."))
    assert _drawn() in text and "1300" not in text
    assert text.startswith("Here it is:") and text.rstrip().endswith("Rent is the most.")


@pytest.mark.asyncio
async def test_a_reply_with_no_chart_gets_the_servers_under_it() -> None:
    ctx = _ctx(chart=asyncio.ensure_future(_done(_drawn())))
    text = await attach_chart(_state(ctx, "Rent is most of your spending."))
    assert text == f"Rent is most of your spending.\n\n{_drawn()}\n"


@pytest.mark.asyncio
async def test_a_chart_late_past_the_wait_leaves_only_a_checked_model_chart() -> None:
    """The wait runs out: the model's chart is held to the same check, and its rent of 1300
    (the user wrote 1200) is no picture at all."""

    async def slow() -> str | None:
        await asyncio.sleep(30)
        return _drawn()

    task = asyncio.ensure_future(slow())
    ctx = _ctx(chart=task)
    text = await attach_chart(
        _state(ctx, f"Chart:\n\n{_MODEL_CHART}", _settings(chart_wait_seconds=0.01))
    )
    await asyncio.sleep(0)
    assert task.cancelled()
    assert "```chart" not in text and "Chart:" in text


@pytest.mark.asyncio
async def test_a_failed_chart_is_no_chart() -> None:
    async def fails() -> str | None:
        raise RuntimeError("down")

    ctx = _ctx(chart=asyncio.ensure_future(fails()))
    assert await attach_chart(_state(ctx, "Rent is the most.")) == "Rent is the most."


@pytest.mark.asyncio
async def test_a_stopped_reply_stops_the_chart() -> None:
    task = asyncio.ensure_future(asyncio.sleep(30))
    ctx = _ctx(chart=task)
    state = _state(ctx, "Rent")
    state.was_cancelled = True
    assert await attach_chart(state) == "Rent"
    await asyncio.sleep(0)
    assert task.cancelled()


@pytest.mark.asyncio
async def test_a_turn_with_no_chart_is_left_alone() -> None:
    assert await attach_chart(_state(_ctx(), f"x {_MODEL_CHART}")) == f"x {_MODEL_CHART}"


@pytest.mark.asyncio
async def test_start_chart_reads_only_a_chart_of_the_users_numbers() -> None:
    draw = AsyncMock(return_value=None)
    with patch.object(chart_turn, "draw_chart", draw):
        started = start_chart(_settings(), _ctx())
        assert started is not None
        await started
        assert draw.await_args is not None and draw.await_args.kwargs["named"] == "bar"
        assert start_chart(_settings(), _ctx("Plot y = 2x + 3")) is None
        assert (
            start_chart(_settings(), _ctx("Make a scatter plot of x: 1, 2, 3 and y: 4, 5, 6"))
            is None
        )
        assert start_chart(_settings(data_charts_enabled=False), _ctx()) is None
        assert start_chart(_settings(), _ctx(instant_reply="4")) is None


@pytest.mark.asyncio
async def test_a_failed_read_draws_nothing() -> None:
    with (
        patch(
            "app.gateways.structured_completion.complete_structured",
            AsyncMock(side_effect=RuntimeError("down")),
        ),
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False)),
        patch("app.core.redis.get_redis_client", lambda: object()),
    ):
        assert await chart_read.draw_chart(_LINE, _LINE, _settings()) is None


@pytest.mark.asyncio
async def test_a_read_past_the_spend_cap_draws_nothing() -> None:
    ask = AsyncMock()
    with (
        patch("app.gateways.structured_completion.complete_structured", ask),
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=True)),
        patch("app.core.redis.get_redis_client", lambda: object()),
    ):
        assert await chart_read.draw_chart(_LINE, _LINE, _settings()) is None
    ask.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_read_draws_its_checked_chart() -> None:
    with (
        patch(
            "app.gateways.structured_completion.complete_structured",
            AsyncMock(return_value=_READING),
        ),
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False)),
        patch("app.core.redis.get_redis_client", lambda: object()),
    ):
        assert await chart_read.draw_chart(_LINE, _LINE, _settings(), named="bar") == _drawn()
        assert await chart_read.draw_chart(_LINE, _LINE, _settings(), named="pie") is None


def test_the_chart_pass_runs_after_the_figure() -> None:
    names = [finalize_pass.name for finalize_pass in FINALIZE_PASSES]
    assert names.index("data_chart") > names.index("figure")


def _scores(count: int) -> str:
    return "My class's test scores: " + ", ".join(str(40 + (i * 7) % 60) for i in range(count))


def test_a_follow_up_holds_the_chart_to_the_whole_earlier_list() -> None:
    """Review (2026-11-14): "graph it" quoted the earlier list cut at 600 characters, and the
    chart was grounded in that cut text, so a long list drew part of its data."""
    from app.modules.chat.chart_turn import chart_turn

    long_list = _scores(150)
    assert 600 < len(long_list) <= 2000
    turn = chart_turn("graph it", [("user", long_list), ("assistant", "Nice spread.")])
    assert turn is not None and turn[0] == long_list
    cut = ChartRequest(kind="histogram", values=long_list.split(": ")[1].split(", ")[:80])
    assert chart_read.chart_for_reading(cut, turn[0], None) is None
    whole = ChartRequest(kind="histogram", values=long_list.split(": ")[1].split(", "))
    assert chart_read.chart_for_reading(whole, turn[0], None) is not None


@pytest.mark.parametrize("line", [_scores(600) + ". Make a histogram.", "graph it"])
def test_data_longer_than_the_read_is_shown_is_not_judged(line: str) -> None:
    """A read of its first part would draw a chart of part of the data: no chart turn."""
    from app.modules.chat.chart_turn import chart_turn

    earlier = [("user", _scores(600)), ("assistant", "Got it.")]
    assert len(_scores(600)) > chart_read.MAX_DATA_CHARS
    assert chart_turn(line, earlier) is None


@pytest.mark.asyncio
async def test_draw_chart_refuses_data_too_long_to_read_whole() -> None:
    ask = AsyncMock()
    with patch("app.gateways.structured_completion.complete_structured", ask):
        assert await chart_read.draw_chart("graph it", _scores(600), _settings()) is None
    ask.assert_not_awaited()


_DEPTHS = (
    "find the pressure at a depth of 10m, 100m, 1000 m and at the bottom of the ocean "
    "(2000 m.) Consider density of ocean water 1030kg/m3 and g = 10m/s2."
)
_CARDS = [103000.0, 1030000.0, 10300000.0, 20600000.0]


def _line_chart(points: list[tuple[str, float]]) -> str:
    import json

    values = [{"depth": label, "p": value} for label, value in points]
    spec = {
        "data": {"values": values},
        "mark": "line",
        "encoding": {
            "x": {"field": "depth", "type": "ordinal"},
            "y": {"field": "p", "type": "quantitative"},
        },
    }
    return f"Pressure climbs.\n\n```chart\n{json.dumps(spec)}\n```\n"


def test_a_chart_of_the_reply_before_s_answer_cards_is_kept() -> None:
    """Grade 8 round, t29: "can you show this on a graph?" charted the four pressures the
    reply before gave, and the chart was taken out (not the user's numbers)."""
    labels = ["10 m", "100 m", "1000 m", "2000 m"]
    kept = chart_turn.placed_charts(
        _line_chart(list(zip(labels, _CARDS, strict=True))), None, _DEPTHS, _CARDS
    )
    assert '"label":"2000 m","value":20600000' in kept


@pytest.mark.parametrize(
    "points",
    [
        # A value that is no card's, the cards out of order, a card left out, a label the
        # question never wrote.
        [("10 m", 103000.0), ("100 m", 999.0), ("1000 m", 1.03e7), ("2000 m", 2.06e7)],
        [("10 m", 1030000.0), ("100 m", 103000.0), ("1000 m", 1.03e7), ("2000 m", 2.06e7)],
        [("10 m", 103000.0), ("100 m", 1030000.0), ("1000 m", 1.03e7)],
        [("5 m", 103000.0), ("100 m", 1030000.0), ("1000 m", 1.03e7), ("2000 m", 2.06e7)],
    ],
)
def test_a_chart_that_is_not_exactly_the_cards_goes(points: list[tuple[str, float]]) -> None:
    assert "```chart" not in chart_turn.placed_charts(_line_chart(points), None, _DEPTHS, _CARDS)


def test_the_cards_numbers_are_read_in_order() -> None:
    from app.modules.charts.answers import answer_values

    reply = (
        "```answer\nverified: false\n103000\\,\\mathrm{Pa}\n```\n\n"
        "```answer\n1.03 \\times 10^{6}\\,\\mathrm{Pa}\n```\n"
    )
    assert answer_values(reply) == [103000.0, 1030000.0]
    assert answer_values(reply + "```answer\nThe graph is a straight line.\n```") == []


_WEEK = "can u make a chart of my hours this week, mon 5 tue 0 wed 6 thu 4 fri 8 sat 7 sun 0"
# The model's pie with a number of its own (fri 9): it does not hold, so it goes.
_WRONG_PIE = (
    '```chart\n{"data":{"values":[{"label":"mon","value":5},{"label":"wed","value":6},'
    '{"label":"fri","value":9}]},"mark":{"type":"arc"},"encoding":{"theta":{"field":"value",'
    '"type":"quantitative"},"color":{"field":"label","type":"nominal"}}}\n```'
)


def test_a_chart_taken_out_takes_its_caption_with_it() -> None:
    """leo#49 (500-turn chat test, 2026-12-03): "I couldn't draw this graph." sat beside "Your
    week's hours as a pie chart…", a caption of a chart that was not there."""
    reply = (
        "Your week's hours as a pie chart, with each day's share of the 30 total.\n\n"
        f"{_WRONG_PIE}\n\nFriday is the largest share at **8 hours**."
    )
    out = chart_turn.placed_charts(reply, None, _WEEK)
    assert "```chart" not in out
    assert "pie chart" not in out
    assert "Friday is the largest share" in out


def test_a_caption_stays_beside_the_servers_chart() -> None:
    reply = f"Your week's hours as a pie chart.\n\n{_WRONG_PIE}"
    drawn = '```chart\n{"mark":"bar"}\n```'
    out = chart_turn.placed_charts(reply, drawn, _WEEK)
    assert out.startswith("Your week's hours as a pie chart.")
    assert drawn in out


def test_a_caption_takes_only_its_own_sentence() -> None:
    """Review of #2762: the answer before the caption stays."""
    reply = f"At $15.50 an hour you'd earn **$465** before taxes. Here's the chart.\n\n{_WRONG_PIE}"
    out = chart_turn.placed_charts(reply, None, _WEEK)
    assert out.strip() == "At $15.50 an hour you'd earn **$465** before taxes."


@pytest.mark.parametrize(
    "before",
    [
        # Review 2 of #2762: only a prose caption line goes.
        "## Your week",
        "Your hours:\n- Mon: 5\n- Fri: 8 (the biggest slice in the chart)",
        "1. Mon 5\n2. Fri 8, the top of the chart",
    ],
)
def test_no_heading_or_list_is_taken_for_a_caption(before: str) -> None:
    out = chart_turn.placed_charts(f"{before}\n\n{_WRONG_PIE}", None, _WEEK)
    assert out.strip() == before


@pytest.mark.parametrize(
    "caption",
    ["**Your week's hours as a pie chart.**", "*Here's your chart.*"],
)
def test_a_bold_or_italic_caption_goes_too(caption: str) -> None:
    """Local review of #2762: the bullet rule read "**" and "*" as list marks."""
    out = chart_turn.placed_charts(f"{caption}\n\n{_WRONG_PIE}", None, _WEEK)
    assert out.strip() == ""


def test_a_numbered_chart_has_no_axis_title() -> None:
    """The points are the server's count, not a word of the user's: "quiz" is written in the
    message, yet the axis over 1..5 is untitled (review of #2979)."""
    import json

    from app.modules.charts.read import chart_from_request
    from app.modules.charts.request import ChartRequest

    text = "my chem quiz scores this semester were 72, 78, 85, 81 and 90. can u make a chart"
    request = ChartRequest.model_validate(
        {
            "kind": "line",
            "points": [
                {"label": f"quiz {n}", "value": v} for n, v in enumerate(["72", "78", "85"], 1)
            ]
            + [{"label": "quiz 4", "value": "81"}, {"label": "quiz 5", "value": "90"}],
            "label_name": "quiz",
            "value_name": "score",
        }
    )
    fence = chart_from_request(request, text)
    assert fence is not None
    spec = json.loads(fence.split("\n")[1])
    assert spec["encoding"]["x"]["title"] is None


_RETRY = "ok can u try that chart again? my spending was rent 1200, food 400, transport 150"


def _read_says(picture: str) -> asyncio.Future[Any]:
    from types import SimpleNamespace

    read: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    read.set_result(SimpleNamespace(picture=picture, hint_only=False))
    return read


@pytest.mark.asyncio
async def test_a_chart_the_read_asks_for_in_other_words_is_drawn() -> None:
    """ "ok can u try that chart again? my chem quiz scores were ..." asked for a chart in
    no words the chart readers know: the turn's read called it a graph, and nothing was
    drawn (QA chat, 2026-12-09). Now the read decides, and the server draws and places it."""
    assert chart_turn.chart_turn(_RETRY, []) is None  # no word rule reads it
    draw = AsyncMock(return_value=_drawn())
    with patch.object(chart_turn, "draw_chart", draw):
        ctx = _ctx(_RETRY, live_read=_read_says("graph"))
        ctx.chart = start_chart(_settings(), ctx)
        assert ctx.chart is not None
        text = await attach_chart(_state(ctx, "Here are your numbers side by side."))
    assert _drawn() in text
    assert draw.await_args is not None and draw.await_args.args[1] == _RETRY


@pytest.mark.asyncio
async def test_a_read_that_asks_no_graph_draws_nothing_and_leaves_the_reply() -> None:
    draw = AsyncMock(return_value=_drawn())
    with patch.object(chart_turn, "draw_chart", draw):
        ctx = _ctx(_RETRY, live_read=_read_says("none"))
        ctx.chart = start_chart(_settings(), ctx)
        reply = f"Here it is:\n\n{_MODEL_CHART}"
        assert await attach_chart(_state(ctx, reply)) == reply
    draw.assert_not_awaited()
    # A line with no numbers of the user's, or no read, starts nothing.
    assert (
        start_chart(_settings(), _ctx("try that chart again", live_read=_read_says("graph")))
        is None
    )
    assert start_chart(_settings(), _ctx(_RETRY)) is None


@pytest.mark.asyncio
async def test_the_read_never_charts_what_the_word_rules_leave_out() -> None:
    """Code that draws a chart, and a turn a subject solved (its own graph), get no data
    chart from the read either (review of #2991)."""
    from app.services.solving import VerifiedMathBlock

    graph = _read_says("graph")
    code = "Write python code that draws a bar chart of rent 1200, food 400, transport 150"
    assert start_chart(_settings(), _ctx(code, live_read=graph)) is None
    solved = VerifiedMathBlock(text="points", subject="math")
    points = "Plot the points (1, 2), (3, 5) and (4, 7) and the rest 9, 10, 11"
    assert start_chart(_settings(), _ctx(points, live_read=graph, verified_subject=solved)) is None


@pytest.mark.asyncio
async def test_a_read_later_than_the_replys_wait_still_draws() -> None:
    """A read that says graph after the reply's own wait: the chart still draws (review of
    #2991: giving up at 1.2 s left "I couldn't draw this graph")."""
    from types import SimpleNamespace

    loop = asyncio.get_running_loop()
    late: asyncio.Future[Any] = loop.create_future()
    loop.call_later(0.3, late.set_result, SimpleNamespace(picture="graph"))
    draw = AsyncMock(return_value=_drawn())
    with patch.object(chart_turn, "draw_chart", draw):
        task = start_chart(_settings(live_read_wait_seconds=0.05), _ctx(_RETRY, live_read=late))
        assert task is not None
        assert await task == _drawn()


@pytest.mark.asyncio
async def test_a_curve_on_a_money_or_physics_turn_is_no_chart_of_the_users_numbers() -> None:
    """The read's graph is a curve there: a card's balance falling, a v-t graph (review of
    #2991)."""
    from types import SimpleNamespace

    card = "I owe 5000 on my card at 22% APR and pay 200 a month, show me how the balance drops"
    assert (
        start_chart(_settings(), _ctx(card, live_read=_read_says("graph"), money=object())) is None
    )
    read: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    read.set_result(SimpleNamespace(picture="graph", subject="physics"))
    draw = AsyncMock(return_value=_drawn())
    with patch.object(chart_turn, "draw_chart", draw):
        task = start_chart(_settings(), _ctx(_RETRY, live_read=read))
        assert task is not None and await task is None
    draw.assert_not_awaited()


@pytest.mark.asyncio
async def test_asked_and_not_drawn_a_wrong_model_chart_goes() -> None:
    """The read asked for the chart and the server drew none: the model's own chart is held to
    the same check, and its rent of 1300 (the user wrote 1200) goes (review of #2991)."""
    draw = AsyncMock(return_value=None)
    with patch.object(chart_turn, "draw_chart", draw):
        ctx = _ctx(_RETRY, live_read=_read_says("graph"))
        ctx.chart = start_chart(_settings(), ctx)
        text = await attach_chart(_state(ctx, f"Here it is:\n\n{_MODEL_CHART}"))
    assert "1300" not in text


@pytest.mark.asyncio
async def test_a_list_the_maths_reader_declined_is_still_charted() -> None:
    """The maths reader tried "my chem quiz scores were ..." and declined it (unverified
    maths): no curve of its own, so the read's chart still starts; an unverified physics
    turn's graph is a curve and starts none (QA chat, 2026-12-10)."""
    draw = AsyncMock(return_value=_drawn())
    with patch.object(chart_turn, "draw_chart", draw):
        maths = _ctx(_RETRY, live_read=_read_says("graph"), unverified_subject="math")
        assert start_chart(_settings(), maths) is not None
    physics = _ctx(_RETRY, live_read=_read_says("graph"), unverified_subject="physics")
    assert start_chart(_settings(), physics) is None
    # Points on a plane the maths reader declined are its figure's, no chart of data (review
    # of #2992).
    for points in (
        "Plot the points (1, 2), (3, 5) and (4, 7)",
        "Show the points (1, 2), (3, 5) and (4, 7) and the line joining them",
    ):
        unverified = _ctx(points, live_read=_read_says("graph"), unverified_subject="math")
        assert start_chart(_settings(), unverified) is None


def test_a_chart_asked_in_so_many_words_keeps_its_pairs() -> None:
    """ "Make a chart of my weight by week: (1, 70), (2, 69), (3, 68)" asks a chart: the
    points rule is no exclusion of it (review of #2992)."""
    from app.modules.turn_reading.chart import is_chart_question

    assert is_chart_question("Make a chart of my weight by week: (1, 70), (2, 69), (3, 68)")
    assert not is_chart_question("Plot the points (1, 2), (3, 5) and (4, 7)")


@pytest.mark.asyncio
@pytest.mark.parametrize("ready", [False, True])
async def test_guided_turn_discards_a_chart_even_if_already_drawn(ready: bool) -> None:
    from app.modules.chat.decision.decided_turn import decide_from_the_read
    from app.modules.chat.decision.turn_decision import TurnDecision

    read = TurnDecision(live=False, think=False, subject="maths", hint_only=True)
    chart = asyncio.create_task(_done(_drawn()))
    if ready:
        await chart
    ctx = _ctx(chart=chart, live_read=asyncio.create_task(asyncio.sleep(0, result=read)))
    await decide_from_the_read(ctx, _settings())
    hint = "What labels would you put on the horizontal axis?"
    assert await attach_chart(_state(ctx, hint)) == hint
    assert ctx.chart is None
