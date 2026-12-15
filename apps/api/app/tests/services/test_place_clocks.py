"""The time now in a place a time question names comes from the zone database."""

from __future__ import annotations

import time
from datetime import UTC, datetime, tzinfo

import pytest

from app.services.time import place_clocks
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


@pytest.mark.parametrize(
    ("message", "zone"),
    [
        # Date and part-of-day words ask the time there too (review of #2984).
        ("whats the date in auckland rn", "Pacific/Auckland"),
        ("is it already tomorrow in sydney?", "Australia/Sydney"),
        ("is it nighttime in paris right now", "Europe/Paris"),
        ("what day is it in tokyo", "Asia/Tokyo"),
    ],
)
def test_a_date_or_part_of_the_day_asks_the_time_there(message: str, zone: str) -> None:
    assert [key for _city, key in named_zones(message)] == [zone]


def test_the_read_is_told_only_the_places_the_app_shows() -> None:
    """A place with a clock is noted for the read, which leaves it to the app; a country or
    a city the zone database does not name gets no note, and the read searches it."""
    from app.services.time.place_clocks import clock_note

    assert clock_note("what time is it in tokyo rn") == "(The app shows the time now in Tokyo.)"
    assert clock_note("what time is it in japan") == ""
    assert clock_note("whats the time in NYC right now") == ""
    assert clock_note("best day to visit paris") == ""


def test_a_long_message_keeps_its_clock_note_within_the_cut() -> None:
    from app.services.time.place_clocks import with_clock_note

    long = "what time is it in tokyo rn? here's what my cousin sent: " + "ha " * 600
    noted = with_clock_note(long, 1200)
    assert len(noted) <= 1200 and noted.endswith("(The app shows the time now in Tokyo.)")
    # "data" is no time word: an English data plan asks no clock (review of #2984).
    assert named_zones("data plans in tokyo") == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("line", "noted"), [("what time is it in tokyo", True), ("what time is it in japan", False)]
)
async def test_the_read_is_given_the_clock_note(line: str, noted: bool) -> None:
    """The wiring: the read's own message ends with the note for a place the app shows. The
    read is stopped once its message is built, through the public seam alone."""
    from unittest.mock import AsyncMock, patch

    from app.modules.chat.decision import turn_decision
    from app.tests.fakes import isolated_settings

    class Built(Exception):
        pass

    seen: list[str] = []

    def spy(text: str, *args: object, **kwargs: object) -> list[dict[str, str]]:
        seen.append(text)
        raise Built

    with (
        patch.object(turn_decision, "decision_messages", spy),
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False)),
        patch("app.core.redis.get_redis_client", lambda: object()),
        pytest.raises(Built),
    ):
        await turn_decision.read_decision(isolated_settings(), line, earlier=[])
    assert seen and seen[0].endswith("(The app shows the time now in Tokyo.)") is noted


@pytest.mark.wall_clock
def test_a_long_crafted_message_is_read_in_linear_time() -> None:
    """CodeQL py/polynomial-redos: what stands before a city is read from its last words,
    with no regex searched over the message, so a long crafted message reads fast."""
    import time

    from app.services.time.place_clocks import named_zones

    # The regexes this replaced took about 5.3 s on it; the word reads take about 0.2 s.
    message = "what time is it in " + "Aaaa " * 12000 + "London and Tokyo " * 600
    started = time.perf_counter()
    named_zones(message)
    assert time.perf_counter() - started < 2.0
    # The words just before a city still decide, as before.
    assert [city for city, _zone in named_zones("what time is it in London and New York")] == [
        "London",
        "New York",
    ]


@pytest.mark.parametrize(
    ("message", "cities"),
    [
        # A place word glued to punctuation still asks (review 2 of #3046).
        ("What time is it right now\u2014in Tokyo?", ["Tokyo"]),
        ("what's the time...in Tokyo", ["Tokyo"]),
        ("time in London/in Paris", ["London", "Paris"]),
        ("what time is it Tokyo;in London", ["London"]),
    ],
)
def test_a_place_word_glued_to_punctuation_still_asks(message: str, cities: list[str]) -> None:
    assert [city for city, _zone in named_zones(message)] == cities


@pytest.mark.parametrize(
    "gap, joins",
    [
        ("", True),
        (" ", True),
        (", ", True),
        (" and ", True),
        (", and ", True),
        (" OR ", True),
        (" и ", True),
        (" veya ", True),
        (" और ", True),
        (" andy ", False),
        (" and", False),
        (" & ", False),
        (" in ", False),
        (" , , ", False),
    ],
)
def test_joins_list_reads_the_gap_between_two_places(gap: str, joins: bool) -> None:
    assert place_clocks._joins_list(gap) is joins


@pytest.mark.wall_clock
def test_joins_list_reads_a_long_blank_run_at_once() -> None:
    """CodeQL py/polynomial-redos #300: the pattern it replaced backtracked on blank runs."""
    started = time.perf_counter()
    assert place_clocks._joins_list(" " * 200_000 + "x") is False
    assert place_clocks._joins_list(" " * 200_000 + ", and" + " " * 200_000) is True
    assert time.perf_counter() - started < 0.5
