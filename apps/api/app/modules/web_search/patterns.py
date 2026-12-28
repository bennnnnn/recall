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


# A value rounded "to the nearest" something: "the angle of refraction to the nearest degree"
# got "I don't have your location yet" (physics round, 2026-12-17). What rounds is the target,
# not the words around it: a place value, a unit or a number right after "nearest", and the
# phrase ends there ("to the nearest tenth.", "nearest 0.5", "nearest degree and explain").
# A target that names a thing ("nearest 24 hour pharmacy", "nearest dollar store", "nearest
# Days Inn", "nearest 2 ATMs") or anything else after "nearest" ("navigate to the nearest gas
# station", "a round of golf closest to me") stays a place: two rounds of verb lists missed
# new ways to go somewhere (review of #3122). The phone reads the same rule.
_ROUNDING_TARGET = (
    r"(?:\d+(?:\.\d+)?\s*)?(?:whole(?:\s+numbers?)?|integers?|units?|ones|tens?|hundreds?"
    r"|thousands?|millions?|tenths?|hundredths?|thousandths?|halves|half|quarters?"
    r"|(?:\w+\s+)?decimal(?:\s+places?)?|(?:\w+\s+)?significant\s+(?:figures?|digits?)"
    r"|percent(?:age\s+points?)?|%|cents?|penny|pennies|dollars?|pounds?|euros?|birr|rupees?"
    r"|degrees?(?:\s+(?:celsius|fahrenheit))?|°\s*[cf]?|radians?|seconds?|minutes?|hours?|days?"
    r"|weeks?|months?|years?|(?:milli|centi|kilo)?met(?:er|re)s?|[mck]?m|inch(?:es)?|foot|feet"
    r"|yards?|miles?|(?:milli|kilo)?grams?|k?g|ounces?|oz|lbs?|(?:milli)?lit(?:er|re)s?|m?l"
    r"|newtons?|joules?|watts?|volts?|amps?|ohms?|pascals?|kelvin|hertz|hz)"
    r"|\d+(?:\.\d+)?"
)
_ROUNDS_TO = re.compile(
    rf"\b(?:nearest|closest)\s+(?:{_ROUNDING_TARGET})(?![\w-])"
    r"(?=\s*(?:$|[.,;:!?)]|\b(?:and|or|please|if|then|so|but|when|using|with|as|for|in|of)\b))",
    re.IGNORECASE,
)


def rounds_to_nearest(text: str) -> bool:
    """The message rounds a value "to the nearest" something rather than asking for a place."""
    return _ROUNDS_TO.search(text) is not None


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


# Times written with a capital: the calendar's months and weekdays, the parts of a day,
# and the holidays a meal or an outing is planned around.
A_TIME = re.compile(
    r"(?:January|February|March|April|May|June|July|August|September|October|November"
    r"|December|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Morning|Afternoon"
    r"|Evening|Night|Tonight|Today|Tomorrow|Weekend|Christmas|Easter|Thanksgiving|Halloween"
    r"|Ramadan|Eid|Diwali|Hanukkah|Passover|Lent|Valentine|New\s+Year|Meskel|Timkat|Genna)\b"
)


# "best … in": a place by its name, or the user's own area. Any other "in" is no place near
# them: "what is the best country to live in?" got "I don't have your location yet", as "the
# best player in the world?" would (live, 2026-12-28), and "in the NBA" names no place, nor
# "to visit Japan in April".
_IN_A_NAMED_PLACE = re.compile(rf"\b[Ii][Nn]\s+(?!(?:The|A|I)\b|{A_TIME.pattern})[A-Z]")
_IN_THEIR_AREA = re.compile(
    r"\bin\s+(?:(?:down|mid|up)?town\b|(?:the|this|my|our)\s+(?:[a-z]+\s+)?(?:area|city|town|cent(?:er|re)|neighbou?rhood"
    r"|region|vicinity|location|locality|district|zip\s?code|postcode|suburb|village|community|part\s+of\s+town)\b"
    r"|(?:this|my|our)\s+(?:state|county|province|country|hometown|street)\b"
    r"|a\s+[\w-]+\s+(?:\w+\s+)?radius\b)",
    re.IGNORECASE,
)


def best_near_phrase(text: str) -> bool:
    """True for 'best … near/around/by …' or 'best … in <a place>' without ``best.+near`` ReDoS."""
    low = text.lower()
    start = 0
    while True:
        i = _find_word(low, "best", start)
        if i == -1:
            return False
        rest = text[i + 4 : i + 4 + _GEO_PHRASE_GAP]
        if any(_find_word(rest.lower(), w) != -1 for w in ("near", "around", "by")):
            return True
        if _IN_A_NAMED_PLACE.search(rest) or _IN_THEIR_AREA.search(rest):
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
