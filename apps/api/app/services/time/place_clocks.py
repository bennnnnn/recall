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
# The words for the time, the hour, the date and the part of the day in each of the app's
# languages: a place's clock (its weekday, date and time) is given only when the message asks
# something about time. "whats the date in auckland rn", "is it already tomorrow in sydney?"
# and "is it nighttime in paris right now" got none, and the read no longer searches them
# (review of #2984). Devanagari and Ethiopic words end in vowel signs no word boundary
# follows, so they carry none.
_TIME_WORDS = re.compile(
    r"\b(?:time|times|clock|o'clock|hour|hours|timezone|date|day|today|tomorrow|tonight|"
    r"yesterday|night|nighttime|morning|afternoon|evening|hora|horas|fecha|día|dia|mañana|"
    r"noche|heure|heures|jour|demain|nuit|amanhã|noite|saat|tarih|gün|yar\u0131n|gece|"
    r"время|времени|час|часов|дата|день|завтра|ночь)\b|समय|बजे|तारीख|दिन|रात|ሰዓት|ቀን|ነገ|ሌሊት",
    re.IGNORECASE,
)
# The place a time is asked of: after "in", "at" or their peers ("time in Tokyo", "en
# Madrid", "à Paris", "в Москве"), or before the time word or a locative ("Tokyo time",
# "Kolkata में", "Tokyo'da").
# The word just before a city that asks its time ("in London", "à Paris", "в Москве"), with
# "the" after it ("in the UK").
_PLACE_WORDS = frozenset({"in", "at", "en", "à", "a", "em", "no", "na", "в", "во"})
_AFTER = re.compile(r"^(?:'?(?:da|de|ta|te)\b|\s+(?:time|में|के)\b|\s*में)", re.IGNORECASE)
# "The time difference between London and New York": both places are asked.
_BETWEEN_WORD = re.compile(r"\bbetween\b", re.IGNORECASE)
# The words that carry a list of places on: "London and New York", "Tokyo, Seoul or Sydney"
# (and their peers in the app's languages).
_LIST_WORDS = frozenset(
    {"and", "or", "y", "o", "et", "ou", "e", "и", "или", "ve", "veya", "और", "या"}
)
# Words that make a city part of another place's name, in any case: "new jersey", "jersey city".
_NAME_PREFIX_WORDS = frozenset(
    {
        *("new", "nueva", "nuevo", "nova", "novo", "nouvelle", "san", "santa", "saint", "st"),
        *("st.", "port", "fort", "mount", "east", "west", "north", "south", "upper", "lower"),
        *("little", "great"),
    }
)
_NAME_SUFFIX_WORDS = frozenset(
    {"city", "county", "state", "island", "islands", "province", "beach", "heights", "park"}
)
# A clock time the message writes itself ("3 pm", "15:30"): a conversion or a word problem,
# which the time now would mislead.
_WRITTEN_TIME = re.compile(
    r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)|\b\d{1,2}:\d{2}\b", re.IGNORECASE
)
_MAX_PLACES = 3
# What stands just before a city is read from its last words, never by a regex searched over
# the message: a pattern ending in ``\s+$`` searched a long message from every start was
# polynomial on crafted input (CodeQL py/polynomial-redos), and a length cut does not clear it.
_EDGE_PUNCTUATION = "\"'([{«\u201c\u2018¿¡"


def _words_before(before: str, count: int) -> list[str]:
    """The last ``count`` words of ``before`` in lower case, when a space ends it (the city
    stands apart); none when the city is glued to the word before it."""
    if not before or not before[-1].isspace():
        return []
    return [_trailing_word(word).lower() for word in before.rsplit(None, count)[-count:]]


def _trailing_word(token: str) -> str:
    """The word that ends ``token``, after any punctuation glued before it ("now—in" is
    "in", "...in" is "in", "London/in" is "in"), as a regex word boundary read it. A word's
    own dot stays ("st.")."""
    token = token.rstrip(".")
    start = len(token)
    while start > 0 and (token[start - 1].isalnum() or token[start - 1] in "_'-"):
        start -= 1
    return token[start:].lstrip("'-")


def _word_after(after: str, *, comma: bool) -> tuple[int, str] | None:
    """Where the word after a city starts and the word: past a space, or a comma and any
    spaces when ``comma``; None when the city is glued to what follows."""
    at = 0
    if comma and after[:1] == ",":
        at = 1
    elif not after[:1].isspace():
        return None
    while at < len(after) and after[at].isspace():
        at += 1
    end = at
    while end < len(after) and (after[end].isalnum() or after[end] in "_'-"):
        end += 1
    return (at, after[at:end]) if end > at else None


def _place_word_before(before: str) -> bool:
    """ "in London", "in the UK": a word that asks a place's time stands just before it."""
    words = _words_before(before, 2)
    if words and words[-1] in _PLACE_WORDS:
        return True
    return len(words) == 2 and words[-1] == "the" and words[0] in _PLACE_WORDS


def _last_word_is(before: str, word: str) -> bool:
    return _words_before(before, 1) == [word]


def _capitalised_word_before(before: str) -> int | None:
    """Where a capitalised word joined to the city starts ("Paris Texas"), or None."""
    if not before or not before[-1].isspace():
        return None
    head = before.rstrip()
    word = head.rsplit(None, 1)[-1] if head else ""
    word = word.lstrip(_EDGE_PUNCTUATION)
    if not word or not ("A" <= word[0] <= "Z"):
        return None
    if not all(char.isalnum() or char in "_'-" for char in word):
        return None
    return len(head) - len(word)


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
    matches = [m for m in pattern.finditer(text) if not _part_of_longer_name(text, m, pattern)]
    named: list[tuple[str, str]] = []
    last_asked_end: int | None = None
    for match in matches:
        before = text[: match.start()]
        asked = (
            _place_word_before(before)
            or _AFTER.match(text[match.end() :])
            or _last_word_is(before, "between")
            or (_last_word_is(before, "and") and _BETWEEN_WORD.search(before))
            # "in London and New York", "in Tokyo, Seoul or Sydney": the list goes on.
            or (last_asked_end is not None and _joins_list(text[last_asked_end : match.start()]))
        )
        if not asked:
            continue
        last_asked_end = match.end()
        place = cities[match.group(0).lower()]
        if place not in named:
            named.append(place)
    return named[:_MAX_PLACES]


def _joins_list(gap: str) -> bool:
    """The text between two places carries a list on: nothing, a comma, a joining word, or a
    comma and one ("London, Paris", "London and Paris", "London, and Paris"). Read with string
    steps, not a pattern: optional blanks around an optional comma backtrack on a blank run."""
    rest = gap.lstrip()
    if rest.startswith(","):
        rest = rest[1:].lstrip()
    if not rest:
        return True
    word = rest.rstrip()
    # The joining word is followed by a blank before the next place, as written.
    return word != rest and word.lower() in _LIST_WORDS


def _part_of_longer_name(text: str, match: re.Match[str], pattern: re.Pattern[str]) -> bool:
    """A zone city inside a longer place's name: "New Jersey", "Jersey City", "Paris, Texas",
    "London, Ontario". A capitalised word joined to it on either side names another place,
    unless that word is itself a zone city ("Tokyo, Seoul and Sydney")."""
    before, after = text[: match.start()], text[match.end() :]
    if any(word in _NAME_PREFIX_WORDS for word in _words_before(before, 1)):
        return True
    suffix = _word_after(after, comma=False)
    if suffix is not None and suffix[1].lower() in _NAME_SUFFIX_WORDS:
        return True
    joined_before = _capitalised_word_before(before)
    # A capitalised word that opens the message is the question's own ("What's Tokyo time").
    if joined_before is not None and joined_before > 0:
        return True
    joined_after = _word_after(after, comma=True)
    if joined_after is None or not ("A" <= joined_after[1][0] <= "Z"):
        return False
    word_at = match.end() + joined_after[0]
    return pattern.match(text, word_at) is None


def clock_note(message: str | None) -> str:
    """The places whose time now the app shows for ``message``, as the turn's read is told
    them ("(The app shows the time now in Tokyo.)"), or ``""``. The read leaves those to the
    app and searches any other: a country or a city the zone database does not name gets no
    clock (review of #2984)."""
    cities = [city for city, _key in named_zones(message)]
    return f"(The app shows the time now in {', '.join(cities)}.)" if cities else ""


def with_clock_note(message: str, limit: int) -> str:
    """``message`` with its ``clock_note`` after it, the two within ``limit`` characters: the
    read cuts a long message, and the note at its end was cut with it (review of #2984)."""
    note = clock_note(message)
    return f"{message[: limit - len(note) - 1]}\n{note}" if note else message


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
