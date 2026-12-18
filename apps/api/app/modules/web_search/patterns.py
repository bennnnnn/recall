"""Patterns the search tool shapes a query and its places answer with (news, nearby, venues)."""

from __future__ import annotations

import re

from app.modules.web_search.weather import is_weather_request as is_weather_request
from app.services.text.text_normalize import collapse_ws as collapse_ws

_NEWS = re.compile(
    r"\b("
    r"what(?:['\u2019]s| is) (?:happening|going on|new(?!\s+with\s+(?:you|u|ya|yourself)\b)|in the news)"
    r"|top (?:news|stories|headlines)"
    r"|news (?:today|this week|stories)"
    r"|in the world today"
    r"|world news|current events"
    r"|what(?:['\u2019]s| is) cookin(?:['\u2019]|g)?(?: in the world)?"
    r")\b",
    re.IGNORECASE,
)


# Proximity intent — any "near me / nearest / closest …" ask, not a venue-type list.
NEARBY_INTENT = re.compile(
    r"\b("
    r"near\s+me|nearby|around\s+here|in\s+(?:this\s+)?town"
    r"|close\s+(?:by|to\s+me)"
    r"|(?:the\s+)?(?:nearest|closest)\b"
    r")\b",
    re.IGNORECASE,
)


# Abstract "nearest X" subjects — not a maps search. Matched with bounded
# index scans (not ``nearest.+word``) to avoid poly-ReDoS on chat text.
_NON_GEOGRAPHIC_NEAREST_WORDS = (
    "number",
    "numbers",
    "integer",
    "prime",
    "multiple",
    "match",
    "deadline",
    "star",
    "planet",
    "galaxy",
    "sun",
    "moon",
    "approach",
    "analogy",
    "synonym",
    "equivalent",
    "friend",
    "relative",
    "cousin",
    "neighbor",
    "neighbour",
    "guess",
    "approximation",
    "solution",
    "competitor",
    "rival",
)
_GEO_PHRASE_GAP = 120


def _find_word(haystack: str, word: str, start: int = 0) -> int:
    """Index of a whole-word match of ``word`` in lowercase ``haystack``, or -1."""
    n = len(word)
    i = start
    while True:
        i = haystack.find(word, i)
        if i == -1:
            return -1
        before_ok = i == 0 or not haystack[i - 1].isalnum()
        after = i + n
        after_ok = after >= len(haystack) or not haystack[after].isalnum()
        if before_ok and after_ok:
            return i
        i = after


# A rounding target straight after "nearest": "to the nearest degree", "nearest tenth",
# "the nearest whole number", "nearest 10". A unit or a place value is what a value is rounded
# to, never a place to go: "angle of refraction to the nearest degree" got "I don't have your
# location yet" (physics round, 2026-12-17). "the nearest 24-hour pharmacy" stays a place.
_ROUNDED_TO = re.compile(
    r"\b(?:nearest|closest)\s+(?:whole\s+)?(?:"
    r"\d+(?![\w-])|tenths?|hundredths?|thousandths?|tens|hundreds?|thousands?|units?"
    r"|integers?|decimal|significant|degrees?|°|kelvins?|percent(?:age)?|per\s+cent|%"
    r"|cents?|dollars?|penn(?:y|ies)|pounds?|euros?|birr|rupees?"
    r"|(?:milli|centi|kilo)?met(?:re|er)s?|mm|cm|km|seconds?|minutes?|hours?|days?|years?"
    r"|(?:milli|kilo)?grams?|kg|joules?|newtons?|watts?|volts?|amps?|ohms?|pascals?"
    r")(?![\w-])",
    re.IGNORECASE,
)


def non_geographic_nearest(text: str) -> bool:
    """True for 'nearest prime' / 'closest friend' / 'to the nearest degree' — not venue
    search."""
    if _ROUNDED_TO.search(text):
        return True
    low = text.lower()
    for anchor in ("nearest", "closest"):
        start = 0
        while True:
            i = _find_word(low, anchor, start)
            if i == -1:
                break
            rest = low[i + len(anchor) : i + len(anchor) + _GEO_PHRASE_GAP]
            if any(_find_word(rest, w) != -1 for w in _NON_GEOGRAPHIC_NEAREST_WORDS):
                return True
            start = i + 1
    return False


def best_near_phrase(text: str) -> bool:
    """True for 'best … in/near/around/by …' without ``best.+near`` ReDoS."""
    low = text.lower()
    start = 0
    while True:
        i = _find_word(low, "best", start)
        if i == -1:
            return False
        rest = low[i + 4 : i + 4 + _GEO_PHRASE_GAP]
        if any(_find_word(rest, w) != -1 for w in ("in", "near", "around", "by")):
            return True
        start = i + 1


# Implicit nearby intent without saying "near me" (e.g. "where should I eat tonight?").
IMPLICIT_LOCAL = re.compile(
    r"\b(?:"
    r"where\s+(?:should|can|do)\s+(?:I|we)\s+(?:eat|get|find|go|stay|park)"
    r"|where\s+to\s+(?:eat|go|get|stay|park)"
    r"|what(?:'s| is)\s+(?:good|open)\s+(?:around|near|nearby)"
    r")\b",
    re.IGNORECASE,
)


# Real-estate asks that need sale/rent/address clarified — not generic "places near me".
_AMBIGUOUS_NEARBY_SUBJECT = re.compile(
    r"\b(?:"
    r"house|houses|home|homes|property|properties|building|buildings"
    r"|apartment|apartments|condo|condos|flat|flats|unit|units"
    r")\b",
    re.IGNORECASE,
)


_QUALIFIED_NEARBY = re.compile(
    r"\b(?:"
    r"for\s+sale|to\s+(?:buy|rent|lease)|for\s+rent|rentals?|buying|leasing"
    r"|open\s+(?:now|today)|24\s*hours?"
    r"|near\s+\d|at\s+\d|from\s+\d|\d+\s+\w+\s+(?:st|street|ave|avenue|rd|road|blvd|dr|drive|way|ln|lane)\b"
    r")\b",
    re.IGNORECASE,
)


_PROXIMITY_PHRASES = (
    r"\bnear\s+me\b",
    r"\bnearby\b",
    r"\baround\s+here\b",
    r"\bin(?:\s+this)?\s+town\b",
    r"\bclose\s+(?:by|to\s+me)\b",
    r"\b(?:the\s+)?(?:nearest|closest)\b",
    r"\bbest\b",
)
