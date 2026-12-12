"""An everyday reply in the user's own units, the figures a page gave in others converted.

A Chicago weather reply in °F also gave "a -3°C dew point" and "16 km visibility", copied from
its page, though the prompt says to give the weather in the units where they are (QA chat,
2026-12-11: ``EVERYDAY_UNITS_RULE`` and the search hint both ask). Where the phone's zone reads
°F, miles and mph, a reply already in °F has its °C, km and km/h figures converted. A school
question keeps the units it is set in, a Celsius figure given beside its °F in brackets
("68°F (20°C)") stays, and code is never touched.
"""

from __future__ import annotations

import re

from app.modules.chat.markdown_regions import map_prose_outside_fences
from app.services.time.zone_units import IMPERIAL_UNITS, everyday_units

# A figure and its unit, not an aside in brackets after another figure; lengths bounded, so
# a run of digits is read in linear time (CodeQL, #3018).
_CELSIUS = re.compile(r"(?<![\d.(])(-?\d{1,6}(?:\.\d{1,3})?)\s?°\s?C\b")
_KMH = re.compile(r"(?<![\d.(])(\d{1,6}(?:\.\d{1,3})?)\s?km/h\b")
_KM = re.compile(r"(?<![\d.(])(\d{1,6}(?:\.\d{1,3})?)\s?km\b(?!/)")
_MILES_PER_KM = 0.621371


def _fahrenheit(match: re.Match[str]) -> str:
    return f"{round(float(match[1]) * 9 / 5 + 32)}°F"


def _miles(value: float) -> str:
    miles = value * _MILES_PER_KM
    return f"{round(miles)}" if miles >= 10 else f"{miles:.1f}".rstrip("0").rstrip(".")


def in_their_units(text: str, timezone: str | None, *, school: bool) -> str:
    """``text`` with its °C, km and km/h figures in °F, miles and mph, where the phone's zone
    reads those and the reply is in °F already; as it was otherwise."""
    if school or everyday_units(timezone) != IMPERIAL_UNITS or "°F" not in text:
        return text

    def convert(prose: str) -> str:
        prose = _CELSIUS.sub(_fahrenheit, prose)
        prose = _KMH.sub(lambda m: f"{_miles(float(m[1]))} mph", prose)
        return _KM.sub(lambda m: f"{_miles(float(m[1]))} miles", prose)

    return map_prose_outside_fences(text, convert)
