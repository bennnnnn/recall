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


# "To the nearest" a value is rounded to: "the angle of refraction to the nearest degree" got
# "I don't have your location yet" (physics round, 2026-12-17). A rounding target always
# comes as "to the nearest" (or "round … nearest"), so the target itself, a degree, a tenth,
# a mile or a half, needs no list; a bare "nearest X" ("the nearest 2 ATMs", "nearest Dollar
# General") stays a place. "To the nearest" is also the way somewhere ("directions to the
# nearest pharmacy", "how far is it to the nearest town"): it rounds only in a sentence that
# says so (round, correct, accurate, answer) or a comma sets it apart, or one that goes
# nowhere. Near me, nearby or around here always asks about places.
_TO_THE_NEAREST = re.compile(r"\bto\s+the\s+(?:nearest|closest)\b", re.IGNORECASE)
_ROUND_NEAREST = re.compile(r"\bround(?:ed|ing|s)?\b[^.?!\n]{0,120}?\b(?:nearest|closest)\b", re.I)
_ROUNDING_CUE = re.compile(
    r"\b(?:round\w*|correct\w*|accurate\w*|answers?|express\w*|approximat\w*|estimat\w*"
    r"|precis\w*)\b|,\s*$",
    re.IGNORECASE,
)
_GOING = re.compile(
    r"\b(?:get|gets|getting|got|go|goes|going|went|walk\w*|driv\w*|drove|head\w*|ride|rides"
    r"|riding|rode|travel\w*|run|runs|running|ran|way|route|directions?|distance|far|trip"
    r"|commute|take|takes|taking|took|bus|train|taxi|cab|uber|close|near|next|nearby|move"
    r"|moving|bring|send|map|how\s+(?:many|long))\b",
    re.IGNORECASE,
)
_NEAR_THE_USER = re.compile(r"\bnear\s+(?:me|here|us)\b|\bnearby\b|\baround\s+here\b", re.I)
_SENTENCE_END = re.compile(r"[.?!\n](?!\d)")


def rounds_to_nearest(text: str) -> bool:
    """The message rounds a value "to the nearest" something rather than asking for a place."""
    if _NEAR_THE_USER.search(text):
        return False
    if _ROUND_NEAREST.search(text):
        return True
    for match in _TO_THE_NEAREST.finditer(text):
        start = max((m.end() for m in _SENTENCE_END.finditer(text, 0, match.start())), default=0)
        before = text[start : match.start()]
        if _ROUNDING_CUE.search(before) or not _GOING.search(before):
            return True
    return False


def non_geographic_nearest(text: str) -> bool:
    """True for 'nearest prime' / 'closest friend' / 'to the nearest degree' — not venue
    search."""
    if rounds_to_nearest(text):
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
