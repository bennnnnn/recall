"""The everyday units where the phone is, from its timezone (``services/time/zone_units``).

"bet ty. ok random q whats the weather in chicago tmrw, i gotta walk to work" from a phone in
the US got "about 2°C in the morning climbing to 6°C", and the next message was "bro im
american give me fahrenheit" (jordan#87, #88, round 2, 2026-12-05).
"""

from __future__ import annotations

import pytest

from app.services.time.time_context import format_now_awareness
from app.services.time.zone_units import (
    EVERYDAY_UNITS_RULE,
    IMPERIAL_UNITS,
    METRIC_UNITS,
    UK_UNITS,
    everyday_units,
)


@pytest.mark.parametrize(
    ("zone", "units"),
    [
        ("America/Chicago", IMPERIAL_UNITS),
        ("America/New_York", IMPERIAL_UNITS),
        ("Pacific/Honolulu", IMPERIAL_UNITS),
        ("America/Puerto_Rico", IMPERIAL_UNITS),
        ("US/Eastern", IMPERIAL_UNITS),
        ("America/Cayman", IMPERIAL_UNITS),
        ("Pacific/Palau", IMPERIAL_UNITS),
        ("America/Nassau", IMPERIAL_UNITS),
        ("Europe/London", UK_UNITS),
        # Canada and Mexico share the continent, not the units.
        ("America/Toronto", METRIC_UNITS),
        ("America/Mexico_City", METRIC_UNITS),
        ("Europe/Madrid", METRIC_UNITS),
        ("Africa/Addis_Ababa", METRIC_UNITS),
        # No country: nothing is said.
        ("UTC", None),
        ("Etc/GMT+3", None),
        (None, None),
        ("Not/A_Zone", None),
    ],
)
def test_the_phone_s_timezone_names_its_units(zone: str | None, units: str | None) -> None:
    assert everyday_units(zone) == units


def test_a_us_phone_is_told_its_weather_is_in_fahrenheit() -> None:
    text = format_now_awareness("America/Chicago", "en", "whats the weather in chicago tmrw")
    assert EVERYDAY_UNITS_RULE.format(units=IMPERIAL_UNITS) in text


def test_a_spanish_phone_is_told_metric_and_utc_nothing() -> None:
    assert EVERYDAY_UNITS_RULE.format(units=METRIC_UNITS) in format_now_awareness(
        "Europe/Madrid", "es"
    )
    utc = format_now_awareness("UTC", "en")
    for units in (IMPERIAL_UNITS, UK_UNITS, METRIC_UNITS):
        assert EVERYDAY_UNITS_RULE.format(units=units) not in utc


@pytest.mark.asyncio
@pytest.mark.parametrize(("zone", "units"), [("America/Chicago", IMPERIAL_UNITS), ("UTC", None)])
async def test_the_search_result_names_the_user_s_units(
    fake_redis, zone: str, units: str | None
) -> None:
    """Told only in the clock line, a reply to a phone in Chicago still put a forecast page's
    "6°C to 7°C" first (WS-F live replay, 2026-12-06): the units come with the pages too."""
    from unittest.mock import AsyncMock, patch

    from app.core.config import Settings
    from app.gateways.web_search_gateway import WebSearchHit
    from app.modules.web_search.tool import WebSearchAdapter
    from app.tests.tool_context import tool_context

    page = WebSearchHit(
        title="Chicago - weather outlook for 7 December 2026",
        url="https://wisemeteo.com/en/country/united-states-of-america/region/illinois/city/chicago/date/12-07",
        snippet="Monday Chicago Illinois 6° 2° 10% 0.2 mm 19 kmh NW",
    )
    ctx = tool_context(
        redis=fake_redis,
        user_query="ok random q whats the weather in chicago tmrw, i gotta walk to work",
        user_timezone=zone,
    )
    with patch(
        "app.modules.web_search.tool.run_cached_search", AsyncMock(return_value=([page], ["q"]))
    ):
        result = await WebSearchAdapter(Settings()).invoke(
            {"query": "Chicago weather Monday December 7 2026"}, ctx
        )
    note = EVERYDAY_UNITS_RULE.format(units=IMPERIAL_UNITS)
    if units:
        assert result.content.index(note) < result.content.index("[BEGIN UNTRUSTED")
    else:
        assert "{units}" not in result.content and note not in result.content
