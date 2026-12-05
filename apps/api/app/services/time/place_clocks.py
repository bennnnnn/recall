"""The time now in each place a time question names, from the zone database.

"What time is it in Tokyo?" was answered "3:14:46 PM" when it was 2:14 PM there (live QA,
2026-12-04): the reply worked the hour out from the user's clock, or copied it from a
search result. The server knows it: each place named in a message about the time whose
name is a zone's city (``Asia/Tokyo``, ``America/New_York``, ``Africa/Addis_Ababa``) is
given with its time now, beside the user's own clock. Data, not wording: every city the
zone database holds, in any sentence; a message that names no time word gets nothing.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from functools import cache
from zoneinfo import ZoneInfo, available_timezones

from app.services.text.text_normalize import collapse_ws

# Where people live; ``Etc/``, ``Antarctica/`` and the old ``US/``-style names are not.
_REGIONS = frozenset(
    {"Africa", "America", "Asia", "Atlantic", "Australia", "Europe", "Indian", "Pacific"}
)
# Old aliases under a region that name a compass point or an initialism, not a place, and
# one that names another country: ``Pacific/Samoa`` is American Samoa, a day behind Samoa.
_ALIASES = frozenset({"ACT", "LHI", "NSW", "North", "South", "West", "Yancowinna", "Samoa"})
# Zone cities that are everyday words: "a 9am flight to wake up for", "the family reunion",
# "Christmas", "Easter", "an oral exam", "the Stanley Cup", "midway through".
_EVERYDAY = frozenset({"Christmas", "Easter", "Midway", "Oral", "Reunion", "Stanley", "Wake"})
# The word for the time or the hour in each of the app's languages: a place's clock is
# given only when the message asks something about time. Devanagari and Ethiopic words end
# in vowel signs no word boundary follows, so they carry none.
_TIME_WORDS = re.compile(
    r"\b(?:time|times|clock|o'clock|hour|hours|timezone|hora|horas|heure|heures|"
    r"saat|время|времени|час|часов)\b|समय|बजे|ሰዓት",
    re.IGNORECASE,
)
# The place a time is asked of: after "in", "at" or their peers ("time in Tokyo", "en
# Madrid", "à Paris", "в Москве"), or before the time word or a locative ("Tokyo time",
# "Kolkata में", "Tokyo'da").
_BEFORE = re.compile(r"(?:\b(?:in|at|en|à|a|em|no|na|в|во)\s+(?:the\s+)?)$", re.IGNORECASE)
_AFTER = re.compile(r"^(?:'?(?:da|de|ta|te)\b|\s+(?:time|में|के)\b|\s*में)", re.IGNORECASE)
# "The time difference between London and New York": both places are asked.
_BETWEEN = re.compile(r"\bbetween\s+$", re.IGNORECASE)
_BETWEEN_WORD = re.compile(r"\bbetween\b", re.IGNORECASE)
_AND = re.compile(r"\band\s+$", re.IGNORECASE)
# A clock time the message writes itself ("3 pm", "15:30"): a conversion or a word problem,
# which the time now would mislead.
_WRITTEN_TIME = re.compile(
    r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)|\b\d{1,2}:\d{2}\b", re.IGNORECASE
)
_MAX_PLACES = 3
PLACE_CLOCK_LEAD = (
    "The time now in the places they ask about, from the server's clock (for a question about "
    "the time there now; never work an hour out from another zone)"
)


@cache
def _cities() -> tuple[re.Pattern[str], dict[str, tuple[str, str]]]:
    """One pattern over every zone city, longest name first ("Ho Chi Minh" before any part
    of it), and each city's (name, zone) by its lower-case spelling."""
    found: dict[str, tuple[str, str]] = {}
    for key in available_timezones():
        parts = key.split("/")
        if len(parts) != 2 or parts[0] not in _REGIONS or parts[1] in _ALIASES | _EVERYDAY:
            continue
        city = parts[1].replace("_", " ")
        found.setdefault(city.lower(), (city, key))
    names = sorted(found, key=len, reverse=True)
    alternation = "|".join(re.escape(name) for name in names)
    return re.compile(rf"(?<!\w)(?:{alternation})(?!\w)", re.IGNORECASE), found


def named_zones(message: str | None) -> list[tuple[str, str]]:
    """(city, zone) for each zone city a time question names, in the order written."""
    text = collapse_ws(message or "")
    if not text or _TIME_WORDS.search(text) is None or _WRITTEN_TIME.search(text):
        return []
    pattern, cities = _cities()
    named: list[tuple[str, str]] = []
    for match in pattern.finditer(text):
        before = text[: match.start()]
        asked = (
            _BEFORE.search(before)
            or _AFTER.match(text[match.end() :])
            or _BETWEEN.search(before)
            or (_AND.search(before) and _BETWEEN_WORD.search(before))
        )
        if asked is None:
            continue
        place = cities[match.group(0).lower()]
        if place not in named:
            named.append(place)
    return named[:_MAX_PLACES]


def place_clock_lines(now: datetime, message: str | None, clock: Callable[[datetime], str]) -> str:
    """The time now in each place ``message`` asks the time of, or ``""``.

    ``clock`` formats a local time the way the user reads one (12 or 24 hours).
    """
    lines = []
    for city, key in named_zones(message):
        there = now.astimezone(ZoneInfo(key))
        lines.append(
            f"{city} ({key}): {there.strftime('%A')}, {there.strftime('%B')} {there.day}, "
            f"{clock(there)} {there.tzname() or ''}".rstrip()
        )
    if not lines:
        return ""
    return f"{PLACE_CLOCK_LEAD}: " + "; ".join(lines) + "."


def place_clock_line_in(text: str) -> str:
    """The place-clock line a prompt carries, as the reply was given it, or ``""``."""
    start = text.find(PLACE_CLOCK_LEAD)
    if start < 0:
        return ""
    end = text.find(". ", start)
    return text[start : end + 1 if end >= 0 else len(text)]
