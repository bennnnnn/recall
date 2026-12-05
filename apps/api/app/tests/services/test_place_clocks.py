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
        ("what's Tokyo time now", ["Asia/Tokyo"]),
        ("Kolkata में कितने बजे हैं", ["Asia/Kolkata"]),
        ("Сколько времени в Москве?", []),  # "Москве" is no zone name; Moscow is
        ("сколько времени в Moscow", ["Europe/Moscow"]),
        ("what time is it in Apia", ["Pacific/Apia"]),
        # Review of #2842, round 2: every city of a list is asked.
        (
            "what time is it in London and New York right now?",
            ["Europe/London", "America/New_York"],
        ),
        ("time in Tokyo, Seoul and Sydney?", ["Asia/Tokyo", "Asia/Seoul", "Australia/Sydney"]),
        ("hora en Madrid y Lisbon", ["Europe/Madrid", "Europe/Lisbon"]),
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
        "what time is it in Samoa",  # Pacific/Samoa is American Samoa, a day off
        # A zone city inside another place's name (review of #2842, round 2).
        "what time is it in Jersey City?",
        "New Jersey time right now",
        "what time is it in new jersey",
        "what time is it in London, Ontario?",
        "what time is it in Paris, Texas",
        "What time should I wake up for a 9am flight?",  # Pacific/Wake; and a written time
        "What time is the family reunion?",
        "what time is mass at Easter?",
        "A train leaves London at 3 pm and takes 2 hours. What time does it arrive in Paris?",
        "If it's 15:00 in London, what time is it in Tokyo?",  # a conversion, not now
        "how many hours from London to Paris by train",  # no place's time asked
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


def test_the_claim_check_reads_the_prompt_s_own_clock_line() -> None:
    """Review of #2842: the checker's evidence is the line the reply was given, word for word."""
    from types import SimpleNamespace
    from typing import Any, cast

    from app.modules.chat.claim_check import _evidence

    line = place_clock_lines(_NOW, "what time is it in Tokyo?", lambda t: t.strftime("%H:%M"))
    ctx = SimpleNamespace(
        search_sources=[],
        prompt_messages=[
            {"role": "system", "content": f"Current local time: x. {line} Name a date only..."},
            {"role": "user", "content": "what time is it in Tokyo?"},
        ],
        user_message_content="what time is it in Tokyo?",
        memory_hints=[],
    )
    evidence = _evidence(cast(Any, SimpleNamespace(ctx=ctx)))
    assert f"THE SERVER'S CLOCK:\n{line}" in evidence
    assert "Tokyo (Asia/Tokyo): Saturday, December 5, 14:14 JST." in evidence
