"""The time now in a place a time question names comes from the zone database."""

from __future__ import annotations

from datetime import UTC, datetime, tzinfo

import pytest

from app.services.time.place_clocks import named_zones, place_clock_lines
from app.services.time.time_context import format_now_awareness

# 05:14:51 UTC on Saturday 5 December 2026: 2:14 PM in Tokyo (live QA said 3:14 PM).
_NOW = datetime(2026, 12, 5, 5, 14, 51, tzinfo=UTC)


@pytest.mark.parametrize(
    ("message", "zones"),
    [
        ("what time is it in Tokyo?", ["Asia/Tokyo"]),
        ("what time is it in tokyo", ["Asia/Tokyo"]),
        ("time difference between London and New York", ["Europe/London", "America/New_York"]),
        ("qué hora es en Madrid", ["Europe/Madrid"]),
        ("is it night in Addis Ababa right now? what's the time", ["Africa/Addis_Ababa"]),
        ("what time is it in Ho Chi Minh", ["Asia/Ho_Chi_Minh"]),
    ],
)
def test_named_zones_finds_each_place_a_time_question_names(message: str, zones: list[str]) -> None:
    assert [key for _, key in named_zones(message)] == zones


@pytest.mark.parametrize(
    "message",
    [
        "I'm flying to Tokyo next week, what should I pack?",  # no time asked
        "what time is it",  # the user's own clock
        "what time is it in the north",  # an old alias, not a place
        "",
    ],
)
def test_named_zones_names_nothing_without_a_place_and_a_time_ask(message: str) -> None:
    assert named_zones(message) == []


def test_place_clock_lines_says_the_time_there() -> None:
    line = place_clock_lines(_NOW, "what time is it in Tokyo?", lambda t: t.strftime("%H:%M"))
    assert "Tokyo (Asia/Tokyo): Saturday, December 5, 14:14 JST" in line


def test_the_clock_line_carries_the_time_there(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.time.time_context as time_context

    class _Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:  # type: ignore[override]
            return _NOW.astimezone(tz) if tz else _NOW

    monkeypatch.setattr(time_context, "datetime", _Clock)
    text = format_now_awareness("Africa/Addis_Ababa", "en", "what time is it in Tokyo?")
    assert "Current local time: Saturday, December 5, 2026, 8:14:51 AM EAT." in text
    assert "Tokyo (Asia/Tokyo): Saturday, December 5, 2:14:51 PM JST" in text
    assert "Tokyo" not in format_now_awareness("Africa/Addis_Ababa", "en", "hello")
