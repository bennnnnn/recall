"""A few values are a bar each; a histogram only when there is a spread to show or it is asked."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.modules.charts.read import chart_from_request
from app.modules.charts.request import ChartRequest


def _points(fence: str | None) -> list[dict[str, Any]]:
    assert fence is not None
    spec = json.loads(fence.split("\n", 1)[1].rsplit("\n```", 1)[0])
    return list(spec["data"]["values"])


def test_five_scores_are_a_bar_each_numbered_as_written() -> None:
    """ "my test scores this term were 72, 85, 90, 64 and 88 … can you chart them" drew five
    scores in bins (QA chat, 2026-12-12)."""
    question = "my test scores this term were 72, 85, 90, 64 and 88. can you chart them"
    request = ChartRequest(kind="histogram", values=["72", "85", "90", "64", "88"])
    points = _points(chart_from_request(request, question))
    assert [point["label"] for point in points] == ["1", "2", "3", "4", "5"]
    assert [point["value"] for point in points] == [72, 85, 90, 64, 88]


@pytest.mark.parametrize(
    ("question", "values"),
    [
        (
            "show me the distribution of 72, 85, 90, 64 and 88 as a histogram",
            ["72", "85", "90", "64", "88"],
        ),
        (
            "heights: 150, 152, 155, 158, 160, 161, 163, 165, 168, 170, 172, 175",
            ["150", "152", "155", "158", "160", "161", "163", "165", "168", "170", "172", "175"],
        ),
    ],
)
def test_a_histogram_asked_for_or_of_many_values_stays_one(
    question: str, values: list[str]
) -> None:
    points = _points(chart_from_request(ChartRequest(kind="histogram", values=values), question))
    assert "label" not in points[0]


@pytest.mark.parametrize("asked", ["now make it a histogram", "haz un histograma de mis notas"])
def test_a_histogram_asked_in_a_later_message_or_another_language_is_one(asked: str) -> None:
    """The scores, then "now make it a histogram" (review of #3030)."""
    data = "my test scores this term were 72, 85, 90, 64 and 88. can you chart them"
    request = ChartRequest(kind="histogram", values=["72", "85", "90", "64", "88"])
    assert "label" not in _points(chart_from_request(request, data, asked))[0]


def test_the_models_own_histogram_stays_one_when_the_line_asked_for_it() -> None:
    """The read gave no chart in time and the model's histogram is judged: the asking line
    ("now make it a histogram") keeps it a histogram (review of #3030)."""
    from app.modules.chat.chart_turn import placed_charts

    data = "my test scores this term were 72, 85, 90, 64 and 88. can you chart them"
    model = (
        '```chart\n{"$schema":"https://vega.github.io/schema/vega-lite/v5.json","data":{"values":'
        '[{"value":72},{"value":85},{"value":90},{"value":64},{"value":88}]},"mark":"bar",'
        '"encoding":{"x":{"field":"value","bin":true},"y":{"aggregate":"count"}}}\n```\n'
    )
    placed = placed_charts(model, None, data, (), "now make it a histogram")
    assert '"label"' not in placed


def test_a_spreadsheet_is_no_spread() -> None:
    from app.modules.charts.read import _ASKS_A_SPREAD

    assert _ASKS_A_SPREAD.search("my scores from the spreadsheet: 72, 85, 90") is None
    assert _ASKS_A_SPREAD.search("show the spread of my scores") is not None


def test_the_line_before_may_ask_for_the_histogram() -> None:
    """ "can you make a histogram of my test scores?" -> "Sure, what are they?" -> the scores
    (review of #3030)."""
    from types import SimpleNamespace
    from typing import cast

    from app.modules.chat.chart_turn import asked_lines
    from app.modules.chat.turn_prep.context import StreamContext

    ctx = SimpleNamespace(
        user_message_content="72, 85, 90, 64, 88",
        recent_messages=[
            SimpleNamespace(role="user", content="can you make a histogram of my test scores?"),
            SimpleNamespace(role="assistant", content="Sure, what are they?"),
        ],
    )
    assert "histogram" in asked_lines(cast(StreamContext, ctx))


def test_counts_asked_in_words_keep_the_histogram() -> None:
    """ "how many times each number came up" asks for counts (review of #3030)."""
    from app.modules.charts.read import _ASKS_A_SPREAD

    asked = "can you chart how many times each number came up? my dice rolls: 3, 5, 3, 6, 3"
    assert _ASKS_A_SPREAD.search(asked) is not None


@pytest.mark.parametrize(
    ("asked", "spread"),
    [
        ("my daily step counts were 5200, 7100, 8300, 6400 and 9000, can you chart them", False),
        ("does the last one count?", False),
        ("ሂስቶግራም ስራልኝ 72, 85, 90, 64, 88", True),
        ("haz un gráfico de frecuencia: 3, 5, 3, 6", True),
    ],
)
def test_a_count_noun_is_no_ask_for_counts(asked: str, spread: bool) -> None:
    """A data noun ("step counts") asks for no counts; a histogram or frequency asked in
    Amharic or Spanish does (review of #3030)."""
    from app.modules.charts.read import _ASKS_A_SPREAD

    assert (_ASKS_A_SPREAD.search(asked) is not None) is spread


def test_a_histogram_of_part_of_the_numbers_is_never_numbered_bars() -> None:
    """ "…88, then 95 in the final" read without the 95 is no whole list to number: it stays
    the read's histogram, as before (review of #3030)."""
    from app.modules.charts.read import chart_from_request
    from app.modules.charts.request import ChartRequest

    data = "my scores were 72, 85, 90, 64 and 88, then 95 in the final. chart them"
    request = ChartRequest.model_validate(
        {"kind": "histogram", "values": ["72", "85", "90", "64", "88"]}
    )
    fence = chart_from_request(request, data) or ""
    assert '"label"' not in fence
