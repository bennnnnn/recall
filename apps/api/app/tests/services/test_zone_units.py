"""The everyday units where the phone is, from its timezone (``services/time/zone_units``).

"bet ty. ok random q whats the weather in chicago tmrw, i gotta walk to work" from a phone in
the US got "about 2°C in the morning climbing to 6°C", and the next message was "bro im
american give me fahrenheit" (jordan#87, #88, round 2, 2026-12-05).
"""

from __future__ import annotations

import pytest

from app.services.time.time_context import EVERYDAY_UNITS_RULE, format_now_awareness
from app.services.time.zone_units import (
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
