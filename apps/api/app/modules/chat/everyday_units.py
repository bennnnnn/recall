"""An everyday reply in the user's own units: a reading a page gave in others, converted.

A Chicago weather reply in °F also gave "a -3°C dew point" and "16 km visibility", copied from
its page, though the prompt says to give the weather in the units where they are (QA chat,
2026-12-11: ``EVERYDAY_UNITS_RULE`` and the search hint both ask). Where the phone's zone reads
°F, miles and mph, a reply already in °F has a standalone °C, km or km/h reading converted.

A wrong figure is worse than a page's units, so only a reading that is unmistakably one is
converted. Left as written: a reply to a message that names Celsius, °C, km or metric (they
asked for those); a school question, which keeps the units it is set in; a sentence that
already gives the other unit ("68°F (20°C)", "Bake at 180°C (350°F)", "30°C is 86°F"); the
upper end of a range ("2-5°C", "-3 to 5°C"); a difference ("warmer by 5°C"); inline code, a
link and a fence.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from app.modules.chat.markdown_regions import map_prose_outside_fences
from app.services.time.zone_units import IMPERIAL_UNITS, everyday_units

# A figure: a sign that is no hyphen after a digit, then a number, thousands grouped or not.
# The lookbehind holds a match to the whole figure: never its tail after a digit, a comma, a
# point, a letter, a slash or a dash. Lengths are bounded, so a run of digits reads in linear
# time (CodeQL, #3018).
_FIGURE = (
    r"(?<![\w.,/\-\u2212\u2013])(?P<sign>[-\u2212\u2013](?=\d))?"
    r"(?P<num>\d{1,3}(?:,\d{3}){1,3}(?:\.\d{1,3})?|\d{1,6}(?:\.\d{1,3})?)"
)
_CELSIUS = re.compile(_FIGURE + r"\s?°\s?C\b")
_KMH = re.compile(_FIGURE + r"\s?km/h\b")
_KM = re.compile(_FIGURE + r"\s?km\b(?![²³/])")
# What the user asked in: these units, kept.
_ASKED_METRIC = re.compile(r"°\s?C\b|\bcelsius\b|\bcentigrade\b|\bkm\b|\bkilomet|\bmetric\b", re.I)
# Inline code, a link's target and a bare address: never rewritten.
_KEPT_SPAN = re.compile(r"`[^`\n]*`|\]\([^)\n]*\)|https?://\S+")
# A sentence: up to a stop and a space, or a line's end.
_SENTENCE = re.compile(r"[^\n]*?(?:[.!?](?=\s)|\n|$)")
# Before a figure: the lower end of a range, or a difference's "by".
_RANGE_OR_DIFFERENCE = re.compile(
    r"(?:\d\s*(?:to|and|or|-|\u2013|\u2014)\s*|\bby\s+(?:about\s+|around\s+)?)$", re.I
)
_MILES_PER_KM = 0.621371


def _value(match: re.Match[str]) -> float:
    value = float(match["num"].replace(",", ""))
    return -value if match["sign"] else value


def _fahrenheit(value: float) -> str:
    return f"{round(value * 9 / 5 + 32)}°F"


def _miles(value: float) -> str:
    miles = value * _MILES_PER_KM
    return f"{round(miles)}" if miles >= 10 else f"{miles:.1f}".rstrip("0").rstrip(".")


def _converted(
    sentence: str, pattern: re.Pattern[str], write: Callable[[float], str], other: re.Pattern[str]
) -> str:
    """``sentence`` with each standalone ``pattern`` reading written by ``write``; as it was
    when it already names the other unit (``other``)."""
    if other.search(sentence):
        return sentence

    def replace(match: re.Match[str]) -> str:
        if _RANGE_OR_DIFFERENCE.search(sentence[max(0, match.start() - 14) : match.start()]):
            return match[0]
        return write(_value(match))

    return pattern.sub(replace, sentence)


_FAHRENHEIT_NAMED = re.compile(r"°\s?F\b|fahrenheit", re.I)
_MILES_NAMED = re.compile(r"\bmiles?\b|\bmph\b", re.I)


def _sentence_units(sentence: str) -> str:
    sentence = _converted(sentence, _CELSIUS, _fahrenheit, _FAHRENHEIT_NAMED)
    sentence = _converted(sentence, _KMH, lambda km: f"{_miles(km)} mph", _MILES_NAMED)
    return _converted(sentence, _KM, lambda km: f"{_miles(km)} miles", _MILES_NAMED)


def _plain_units(prose: str) -> str:
    """``prose`` with its readings converted outside inline code and links."""
    out: list[str] = []
    last = 0
    for kept in _KEPT_SPAN.finditer(prose):
        out.append(_SENTENCE.sub(lambda s: _sentence_units(s[0]), prose[last : kept.start()]))
        out.append(kept[0])
        last = kept.end()
    out.append(_SENTENCE.sub(lambda s: _sentence_units(s[0]), prose[last:]))
    return "".join(out)


def in_their_units(text: str, timezone: str | None, *, asked: str, school: bool) -> str:
    """``text`` with its standalone °C, km and km/h readings in °F, miles and mph, where the
    phone's zone reads those, the reply is in °F already and ``asked`` names no metric unit;
    as it was otherwise."""
    if school or everyday_units(timezone) != IMPERIAL_UNITS or "°F" not in text:
        return text
    if _ASKED_METRIC.search(asked):
        return text
    return map_prose_outside_fences(text, _plain_units)
