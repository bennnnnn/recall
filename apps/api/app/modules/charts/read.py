"""What chart of their own numbers the user asks for, read by a fast model, drawn by the server.

One short structured call copies the chart's kind and data from the user's words
(``ChartRequest``); ``grounding`` holds every label and number to those words, and ``build``
writes the fence. Nothing here raises into a turn: no read, or a reading that does not hold,
draws nothing.
"""

from __future__ import annotations

import logging
import re

from app.core.config import Settings
from app.models.routing_lanes import ROUTING
from app.modules.charts.build import chart_fence
from app.modules.charts.grounding import (
    grounded_points,
    grounded_title,
    grounded_values,
    numbered_points,
    the_whole_list,
)
from app.modules.charts.request import ChartRequest

logger = logging.getLogger(__name__)

_MAX_TOKENS = 900
# The longest message the read is shown whole. A longer one is not judged
# (``chat.chart_turn``): a read of its first part would draw a chart of part of the data.
MAX_DATA_CHARS = 2000

_PROMPT = (
    "The user wants a chart of numbers they wrote. Say what to chart, as JSON, copied from "
    "their message.\n"
    "\n"
    "Copy every label and every number exactly as the message writes it, in its order. "
    "Never work a number out, total, round, convert or make one up, and never add a "
    "category the message does not name. A category the message gives the rest of a total "
    'to is listed too, with the word "rest" as its value, and the total it is the rest of '
    "(what they earn, have or spend in all) goes in total, never a category: the app works "
    "the rest out (the second example). A number that is anything else (a price, a goal, a "
    "year) is no total. When the last message only "
    'says "chart it" or '
    "names another kind of chart, the data is in the earlier user message.\n"
    "\n"
    'kind: "bar" (categories compared), "pie" (parts of a whole), "line" (values over '
    'time or in order), "histogram" (how a list of raw values is spread), the kind the '
    'user names when they name one; "none" when the data has more than one number per '
    "category, the numbers are not the user's (a search, an example, a formula y = f(x)), "
    "or there is nothing to chart.\n"
    "Fields:\n"
    '- points (bar, pie, line): [{"label": ..., "value": ...}], one per category, value '
    'the number as written ("1,200", "45%").\n'
    '- values (histogram): every raw value as written, in order (["55", "62", "68"]).\n'
    '- label_name: what the categories are, in the user\'s words ("month"), or "".\n'
    '- value_name: what the numbers measure, in the user\'s words ("sales"), or "".\n'
    '- total: the total a "rest" is the rest of, as written ("640"), or "".\n'
    "\n"
    'Example: "Make a bar chart of my spending: rent 1200, food 400, transport 150" -> '
    '{"kind": "bar", "points": [{"label": "rent", "value": "1200"}, {"label": "food", '
    '"value": "400"}, {"label": "transport", "value": "150"}], "label_name": "", '
    '"value_name": "spending"}\n'
    'Example: "I make 640 a month: food 160, phone 45, the rest goes to savings. Pie chart?" '
    '-> {"kind": "pie", "points": [{"label": "food", "value": "160"}, {"label": "phone", '
    '"value": "45"}, {"label": "savings", "value": "rest"}], "label_name": "", '
    '"value_name": "", "total": "640"}'
)


def _message(question: str, data: str) -> str:
    if not data or data == " ".join(question.split()):
        return question[:MAX_DATA_CHARS]
    return f"Earlier user message: {data}\n\nLast message: {question[:MAX_DATA_CHARS]}"


async def read_chart(settings: Settings, question: str, data: str) -> ChartRequest | None:
    """The model's reading of the chart, or None when there is no read."""
    from app.core.redis import get_redis_client
    from app.gateways.structured_completion import complete_structured
    from app.services import quota as quota_service

    try:
        if await quota_service.global_spend_exceeded(get_redis_client(), settings):
            return None
        return await complete_structured(
            settings=settings,
            model_alias=ROUTING.chart_read,
            messages=[
                {"role": "system", "content": _PROMPT},
                {"role": "user", "content": _message(question, data)},
            ],
            schema=ChartRequest,
            max_tokens=_MAX_TOKENS,
            timeout_seconds=settings.chart_read_timeout_seconds,
            allow_fallback=False,
            quiet_timeout=True,
        )
    except Exception as exc:  # A read is a hint: any failure draws nothing.
        logger.info("chart read failed (%s)", type(exc).__name__)
        return None


# Fewer values than this show no spread: a bar each says more (asked for by name, a
# histogram is still drawn).
_SPREAD_MIN = 10  # the chart hint says "under ten" (prompt_constants/chart.py)
# Asked by name in the app's languages (histograma, histogramme, гистограмма, हिस्टोग्राम …),
# or as counts ("how many times each number came up").
_ASKS_A_SPREAD = re.compile(
    r"histogra|гистограм|हिस्टोग्राम|\b(?:distribution|frequenc(?:y|ies)|spread(?!sheet)|"
    r"distribuci|distribuição|répartition|da\u011f\u0131l\u0131m|распределени|"
    r"how\s+(?:many\s+times|often)|tall(?:y|ies)|count\s+(?:how|each|them)|"
    r"frecuencia|fr[ée]quence|frequ[êe]ncia|частот|s[\u0131i]kl[\u0131i]k|आवृत्ति|ድግግሞሽ)|ሂስቶግራም",
    re.IGNORECASE,
)


def chart_from_request(request: ChartRequest, data: str, asked: str = "") -> str | None:
    """The fence for a reading that holds against the user's words (``data``), else None.
    ``asked``: the message that asked for the chart, when it is not the data's ("now make it
    a histogram" after the scores)."""
    label_title = grounded_title(request.label_name, data)
    value_title = grounded_title(request.value_name, data)
    if request.kind == "histogram":
        values = grounded_values(request, data)
        if not values:
            return None
        few = len(values) < _SPREAD_MIN and not _ASKS_A_SPREAD.search(f"{data}\n{asked}")
        # Numbered bars only over the whole list: "…88, then 95 in the final" read without
        # the 95 is no list to number (review of #3030).
        if few and the_whole_list(values, data):
            # "my test scores were 72, 85, 90, 64 and 88 … can you chart them" drew a
            # histogram: five scores in bins say nothing a bar each does not (QA chat,
            # 2026-12-12). A few values are bars, numbered 1 to n as written.
            bars = [(str(at), value) for at, value in enumerate(values, start=1)]
            return chart_fence("bar", pairs=bars, label_title=None, value_title=value_title)
        return chart_fence("histogram", values=values, value_title=value_title)
    if request.kind not in {"bar", "pie", "line"}:
        return None
    pairs = grounded_points(request, data)
    if pairs is None:
        # Numbered by the server: no word of the user's names its points' axis.
        pairs, label_title = numbered_points(request, data), None
    if pairs is not None and request.kind == "pie":
        pairs = _pie_slices(pairs)
    if not pairs:
        return None
    return chart_fence(request.kind, pairs=pairs, label_title=label_title, value_title=value_title)


def _pie_slices(pairs: list[tuple[str, float]]) -> list[tuple[str, float]] | None:
    """A pie's slices: a zero has none, so it is left out; a negative share is no part of a
    whole, so none is drawn. "Can u make it a pie chart?" after a week of hours with Tuesday
    and Sunday at 0 drew nothing, under a reply describing the pie (500-turn chat test,
    2026-12-03)."""
    if any(value < 0 for _, value in pairs):
        return None
    return [(label, value) for label, value in pairs if value > 0] or None


async def draw_chart(
    question: str,
    data: str,
    settings: Settings,
    *,
    named: str | None = None,
    asked: str | None = None,
) -> str | None:
    """The fence of the chart of the user's own numbers (``data``: the message that holds
    them, the question itself or an earlier one), or None. ``named``: the kind the user
    asked for, which the reading must be ("a scatter plot" read as a line is no chart).
    ``asked``: the lines that may name its kind, the question itself when not given."""
    if not settings.data_charts_enabled or not data.strip() or len(data) > MAX_DATA_CHARS:
        return None
    reading = await read_chart(settings, question, data)
    return chart_for_reading(reading, data, named, question if asked is None else asked)


def chart_for_reading(
    request: ChartRequest | None, data: str, named: str | None, asked: str = ""
) -> str | None:
    """The fence for the read's reading: of the kind the user named, when they named one,
    and holding against their words (``chart_from_request``); else None."""
    if request is None or request.kind == "none":
        return None
    if named is not None and request.kind != named:
        return None
    return chart_from_request(request, data, asked)
