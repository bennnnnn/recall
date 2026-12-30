"""A chart of the user's own numbers: drawn by the server beside the reply, put in its place.

The model wrote these charts as Vega specs with numbers nobody checked (owner decision,
2026-11-13). When the message asks for a bar, pie, line or histogram chart of numbers the
user wrote (``turn_reading.chart.own_data_chart``, or, for a line holding the user's numbers
in words those miss, the turn's read saying graph: ``start_chart``), the server reads the
data while the reply
streams and draws it only when every label and value is the user's (``modules/charts``).
Finalize waits for it at most ``chart_wait_seconds`` and puts it where the model's own chart
of those shapes was, or under the reply. With no chart of its own in time, the model's chart
stays only when its numbers check out the same way; one that does not goes, and no picture
is drawn: a wrong picture is never acceptable. A scatter, a box plot or a chart of several
series is not judged here. Nothing here raises into a turn.
"""

from __future__ import annotations

import asyncio
import logging
import re
import weakref
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.core.aio import settled_result
from app.core.config import Settings
from app.modules.charts.answers import answer_values, chart_of_answers
from app.modules.charts.model_chart import model_chart_kind, model_chart_request
from app.modules.charts.read import MAX_DATA_CHARS, chart_from_request, draw_chart
from app.modules.chat.chart_bodies import parse_chart_body
from app.modules.chat.continuation_subject import exchange_pairs
from app.modules.chat.figure_turn import earlier_user_lines
from app.modules.chat.finalize.finalize_subjects import fallback_text
from app.modules.turn_reading.chart import (
    chart_of_public_facts,
    chart_ruled_out,
    holds_data,
    points_on_a_plane,
)
from app.modules.turn_reading.chart_data import named_chart_kind, own_data_chart
from app.services.prompt_safety import text_before_attachment_markers
from app.services.text.fence_langs import CHART_LANGS
from app.services.text.md_fence_scan import iter_fences, line_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.turn_prep.context import StreamContext

logger = logging.getLogger(__name__)


def chart_turn(line: str, earlier: Sequence[tuple[str, str]]) -> tuple[str, str | None] | None:
    """The message whose numbers the turn's chart holds to, and the kind the user named;
    None for a turn the server draws no chart for (no numbers of the user's, or a kind of
    chart that is not one of its four)."""
    data = own_data_chart(line, earlier)
    if not data or len(data) > MAX_DATA_CHARS:
        # Longer than the read is shown: a chart of its first part would be a wrong picture.
        return None
    named = named_chart_kind(line) or (named_chart_kind(data) if data != line else None)
    return None if named == "other" else (data, named)


def _turn_of(ctx: StreamContext) -> tuple[str, str | None] | None:
    """``chart_turn`` of the context's message and the chat before it."""
    line = ctx.user_message_content or ""
    return chart_turn(line, exchange_pairs(ctx.recent_messages or [])) if line.strip() else None


def asked_lines(ctx: StreamContext) -> str:
    """The turn's line and the user's one before it, which may name the chart's kind: "can you
    make a histogram of my scores?" -> "Sure, what are they?" -> "72, 85, 90, 64, 88"
    (review of #3030)."""
    line = ctx.user_message_content or ""
    return "\n".join([line, *earlier_user_lines(ctx.recent_messages, line, 1)])


def start_chart(settings: Settings, ctx: StreamContext) -> asyncio.Task[str | None] | None:
    """The chart's task, for a turn that asks to chart numbers the user wrote: in words the
    chart readers know, or, for a message holding the user's numbers, in any words the
    turn's read calls a graph ("ok can u try that chart again? my chem quiz scores were 72,
    78, 85, 81 and 90" asked in none of theirs; QA chat, 2026-12-09)."""
    if not settings.data_charts_enabled or ctx.instant_reply:
        return None
    line = ctx.user_message_content or ""
    turn = _turn_of(ctx)
    if turn is not None:
        data, named = turn
        return asyncio.create_task(
            draw_chart(line, data, settings, named=named, asked=asked_lines(ctx))
        )
    # A turn a subject solved, or one a subject or the money card answers, draws its own
    # picture (points of a curve, a v-t graph, a balance falling): their "graph" is a curve.
    # A maths reader that tried the user's list and declined it owns nothing: "my chem quiz
    # scores were 72, 78, 85, 81 and 90" is an unverified maths turn (QA chat, 2026-12-10).
    unverified = getattr(ctx, "unverified_subject", None)
    owned = ctx.verified_subject is not None or unverified in _CURVE_SUBJECTS
    money = getattr(ctx, "money", None) is not None
    unworded = None if owned or money else _data_the_read_may_chart(line)
    if unworded is None or ctx.live_read is None:
        return None
    task = asyncio.create_task(
        _drawn_if_the_read_asks(line, unworded, ctx.live_read, settings, asked_lines(ctx))
    )
    _BY_THE_READ[task] = unworded
    return task


# The chart tasks started for the read to decide, with the data each holds to, and those
# whose read asked for the chart.
_BY_THE_READ: weakref.WeakKeyDictionary[asyncio.Task[str | None], str] = weakref.WeakKeyDictionary()
_ASKED_BY_THE_READ: weakref.WeakSet[asyncio.Task[Any]] = weakref.WeakSet()
# The read's subjects whose "graph" is a curve of their own (review of #2991).
_CURVE_SUBJECTS = frozenset({"money", "physics"})


def _data_the_read_may_chart(line: str) -> str | None:
    """The user's own numbers in ``line`` (no formula, no chart of facts a search finds), as
    the chart holds to them, or None."""
    data = " ".join(text_before_attachment_markers(line).split())
    if not data or len(data) > MAX_DATA_CHARS or not holds_data(data):
        return None
    if chart_ruled_out(data) or points_on_a_plane(data) or chart_of_public_facts(data):
        return None
    return data


async def _drawn_if_the_read_asks(
    line: str, data: str, read: asyncio.Future[Any], settings: Settings, asked: str
) -> str | None:
    """The chart, once the turn's read says the message asks for a graph; None otherwise.
    The read is waited for as long as it runs (its own timeout bounds it, and finalize waits
    for the chart no longer than ``chart_wait_seconds``): a read that answered after the
    reply's own wait left "I couldn't draw this graph" (review of #2991)."""
    await asyncio.wait([read])
    decided = settled_result(read)
    named = named_chart_kind(line)
    if decided is None or getattr(decided, "picture", None) != "graph" or named == "other":
        return None
    # A curve the read means on a money or physics turn is no chart of the user's numbers.
    if getattr(decided, "subject", None) in _CURVE_SUBJECTS:
        return None
    # Asked: a model chart of these numbers is now held to the check, as on a word-rule turn.
    if (task := asyncio.current_task()) is not None:
        _ASKED_BY_THE_READ.add(task)
    return await draw_chart(line, data, settings, named=named, asked=asked)


def stop_chart(ctx: StreamContext) -> None:
    if ctx.chart is not None and not ctx.chart.done():
        ctx.chart.cancel()


async def _drawn(task: asyncio.Task[str | None], state: FinalizeState) -> str | None:
    """The server's chart, when it is in within the wait; None otherwise."""
    await state.wait_beside(task, state.settings.chart_wait_seconds)
    if not task.done():
        task.cancel()
        return None
    if task.cancelled() or task.exception() is not None:
        logger.info("chart task failed: %r", None if task.cancelled() else task.exception())
        return None
    return task.result()


def placed_charts(
    text: str, drawn: str | None, data: str, answers: Sequence[float] = (), asked: str = ""
) -> str:
    """The reply with its charts of the four kinds settled. With the server's chart, it takes
    the first one's place and the others go. Without it, a model chart read here (a temporal
    axis and a Chart.js body are read) is rebuilt from its numbers when they hold and taken
    out when they do not; one of several series is not read, so not judged, and stays, as
    a chart of another kind (a scatter, a box plot) does. A model chart of exactly the
    reply before's ``answers`` (its cards' numbers) holds too (``charts.answers``)."""
    pieces: list[str] = []
    cursor = 0
    placed = False
    for fence in iter_fences(text):
        if not fence.closed or fence.lang not in CHART_LANGS:
            continue
        spec = parse_chart_body(text[fence.body_start : fence.body_end])
        if model_chart_kind(spec) is None:
            continue
        request = model_chart_request(spec)
        if drawn is not None:
            # The user's numbers are one series the server drew: the model's chart of these
            # kinds gives way to it, read or not, so there are never two.
            replacement = "" if placed else drawn
            placed = True
        elif request is None:
            continue  # several series: not read here, so not judged (as a scatter is not)
        else:
            replacement = (
                chart_from_request(request, data, asked)
                or chart_of_answers(request, data, answers)
                or ""
            )
        before = text[cursor : fence.start]
        # A model chart taken out with none in its place: its caption ("Your week's hours as a
        # pie chart, with each day's share of the 30 total.") would say one is shown just
        # beside the line that says none was drawn (leo#49, 500-turn chat test, 2026-12-03).
        pieces.append(before if replacement else _without_caption(before))
        pieces.append(replacement)
        cursor = fence.end
    pieces.append(text[cursor:])
    out = "".join(pieces)
    if drawn is not None and not placed:
        out = f"{out.rstrip()}\n\n{drawn}\n" if out.strip() else f"{drawn}\n"
    return out


# A short sentence that names a chart: the caption of the one after it.
_CAPTION = re.compile(r"\b(?:charts?|graphs?|plots?)\b", re.IGNORECASE)
_CAPTION_CHARS = 240
# A line's sentences, each with the space before it; "15.50" ends none.
# A sentence opens where its blanks do, and its closing marks are read from the first of a run
# of them (or right after its first character): from each blank or mark of a long run the
# search read the rest of it again (quadratic, the regex scan of 2026-12-14). On one line.
_SENTENCES = re.compile(r"(?<!\s)\s*\S(?:[.!?]+(?=\s|$)|.*?(?:(?<![.!?])[.!?]+(?=\s|$)|$))")
# A line that is no caption: a heading, a list item, a table row, a quote. A bullet is its
# mark and a space: "**Your week as a pie chart.**" is a bold caption (local review).
_NOT_PROSE = re.compile(r"\s*(?:#|[-*+](?=\s)|[>|]|\d+[.)])")


def _without_caption(before: str) -> str:
    """``before`` without the caption of the chart taken out right after it: the last sentence
    of its last line, when that line is prose and the sentence names a chart. The rest of the
    line stays ("At $15.50 an hour you'd earn $465. Here's the chart." keeps its answer), and
    so do a heading, a list item, a table row, a quote, a fence's line and a lead into the
    chart ("Here is the chart:"), whose place the line saying none was drawn takes
    (``owed_picture.in_place_of_the_lead``)."""
    text = before.rstrip()
    if not text or line_fences(text)[-1] is not None:
        return before
    head, newline, last = text.rpartition("\n")
    if _NOT_PROSE.match(last) or last.rstrip().endswith(":"):
        return before
    sentences = _SENTENCES.findall(last)
    caption = sentences[-1] if sentences else ""
    if not caption.strip() or len(caption) > _CAPTION_CHARS or not _CAPTION.search(caption):
        return before
    kept = f"{head}{newline}{last[: len(last) - len(caption)]}".rstrip()
    return f"{kept}\n\n" if kept else ""


def _answers_before(ctx: StreamContext) -> list[float]:
    """The numbers on the answer cards of the reply before this turn."""
    pairs = exchange_pairs(ctx.recent_messages or [])
    replies = [text for role, text in pairs if role == "assistant"]
    return answer_values(replies[-1]) if replies else []


async def attach_chart(state: FinalizeState) -> str:
    """The chart of the user's numbers in the reply, the model's unchecked one taken out."""
    task = state.ctx.chart
    if task is None:
        return state.text
    turn = _turn_of(state.ctx)
    data = turn[0] if turn is not None else _BY_THE_READ.get(task)
    decision = settled_result(state.ctx.live_read)
    if state.was_cancelled or data is None or (decision is not None and decision.hint_only):
        stop_chart(state.ctx)
        return state.text
    drawn = await _drawn(task, state)
    if drawn is None and turn is None and task not in _ASKED_BY_THE_READ:
        # The read asked no graph: the reply stands as it did before. Asked and none drawn,
        # a model chart is held to the same check (review of #2991).
        return state.text
    # The asking line too: "now make it a histogram" after the scores, when the read gave
    # no chart in time and the model's own histogram is the one judged (review of #3030).
    asked = asked_lines(state.ctx)
    text = placed_charts(state.text, drawn, data, _answers_before(state.ctx), asked)
    if text == state.text:
        return text
    # Committed, so a later pass that falls back keeps the checked chart.
    state.committed = fallback_text(text, server_text=state.server_text)
    return text
