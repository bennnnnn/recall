"""Whether a flagged claim costs its sentence: read in code, not by the checker.

A cheap checker calls claims "unsupported" that a page says outright: "at least 76 deaths"
under "At least 76 people confirmed died" (2026-11-05). Cutting such a sentence costs the
user a sourced answer. A figure is cut only when no page holds any number in it, and
a legal standing (licensed, banned, reinstated) is always cut: matching its words against
a page cleared contradicted ones ("Acme is licensed in Spain" under "Beta is licensed in
Spain, but Acme is licensed in France", review of #2301). An attribution or another detail
is never cut: "France ... beat defending champions Brazil" lost its sentence as a
"status" (2026-11-05), and the checker now names only a legal standing.

A page is what the reply read of it: its title, the day it says it was published (the search
block tells the reply that day) and its text. "Will Saka play today?" was answered from
Yahoo's team news, dated December 5 by that note, and the check, reading only the text, cut
the sentence over its "5" and the answer with it (kebede#169, 2026-12-05).
"""

from __future__ import annotations

import math
import re

from app.gateways.web_search_gateway import SNIPPET_CHARS, WebSearchHit
from app.modules import web_search

_FIGURE = re.compile(r"\d+(?:[.,]\d+)*")
_GROUPED = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_A_YEAR = re.compile(r"(?:19|20)\d\d")
# Only "legal" is offered. A checker that still says "status" called December "dry season"
# one (2026-11-06): a detail, not a standing, so it costs nothing.
_LEGAL = frozenset({"legal"})


def figures(text: str) -> set[str]:
    """The numbers ``text`` states, "1,600" as "1600"; a year alone dates, it states nothing."""
    found = set()
    for figure in _FIGURE.findall(text):
        figure = figure.rstrip(".,")
        if _GROUPED.fullmatch(figure):
            figure = figure.replace(",", "")
        if not _A_YEAR.fullmatch(figure):
            found.add(figure)
    return found


# A measure a page states, for the same measure in the user's units (``zone_units``): a
# Chicago forecast page's "6° 2°" is the reply's "35°F to 43°F" (review of #2886). A minus
# is one only with no digit before it ("6-8°C" is a range), and a converted value is kept
# unsigned, as ``figures`` reads the reply's "-2°C".
_MEASURE = re.compile(
    r"(?<![\d.])-?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*"
    r"(°\s*[CF]?|degrees?(?:\s+[CF]\b)?|km/h|kmh|kph|mph|km|kilomet(?:er|re)s?|mi(?:les?)?|"
    r"mm|cm|m(?:et(?:er|re)s?)?|ft|feet|foot|inch(?:es)?|″|kg|kilograms?|lbs?|pounds?)(?![a-z])",
    re.IGNORECASE,
)
_SIGNED = re.compile(r"(?<![\d.])-(?=\d)")
_C_TO_F = (1.8, 32.0)
_F_TO_C = (5 / 9, -32 * 5 / 9)
_CONVERSIONS: dict[str, tuple[tuple[float, float], ...]] = {
    "c": (_C_TO_F,),
    "f": (_F_TO_C,),
    "°": (_C_TO_F, _F_TO_C),  # A bare degree: either scale.
    "km": ((0.621371, 0.0),),
    "mi": ((1.609344, 0.0),),
    "kg": ((2.204623, 0.0),),
    "lb": ((0.453592, 0.0),),
    "m": ((3.28084, 0.0),),
    "cm": ((0.393701, 0.0),),
    "mm": ((0.0393701, 0.0),),
    "ft": ((0.3048, 0.0),),
    "in": ((2.54, 0.0),),
}
_UNIT_WORDS = (
    (("km/h", "kmh", "kph", "km", "kilomet"), "km"),
    (("mph", "mi"), "mi"),
    (("kg", "kilogram"), "kg"),
    (("lb", "pound"), "lb"),
    (("mm",), "mm"),
    (("cm",), "cm"),
    (("ft", "feet", "foot"), "ft"),
    (("inch", "″"), "in"),
    (("m",), "m"),
)


def _unit(word: str) -> str:
    word = re.sub(r"[\s°]|degrees?", "", word.lower()) or "°"
    if word in ("c", "f", "°"):
        return word
    return next(unit for starts, unit in _UNIT_WORDS if word.startswith(starts))


def converted_figures(text: str) -> set[str]:
    """Each measure ``text`` states, in the other system's unit, as a reply would round it."""
    found: set[str] = set()
    for match in _MEASURE.finditer(text):
        number = float(match.group(1).replace(",", ""))
        if _SIGNED.match(text, match.start()):
            number = -number
        for scale, offset in _CONVERSIONS[_unit(match.group(2))]:
            value = abs(number * scale + offset)
            found |= {str(round(value)), str(math.floor(value)), str(math.ceil(value))}
            found.add(f"{value:.1f}")
    return found


def page_text(page: WebSearchHit, timezone: str | None = None) -> str:
    """``page`` as the reply read it, in the user's ``timezone`` (``web_search.page_as_read``)."""
    return web_search.page_as_read(
        page.title,
        page.published,
        # A link the user gave is read at length: its late figures are evidence too.
        page.snippet if page.provider == "direct" else page.snippet[:SNIPPET_CHARS],
        timezone,
    )


def costs_its_sentence(
    quote: str, kind: str, pages: list[WebSearchHit], timezone: str | None = None
) -> bool:
    """A legal standing, or a figure no page states: what a reader would act on. An
    attribution or a detail beside the answer is not worth the sentence that carries it."""
    if kind in _LEGAL:
        return True
    stated = figures(quote)
    # A figure written out ("three million") has no number the pages can be read for. One
    # that a page partly states is sourced: "28°C … until 10 AM" lost the temperature over
    # an hour no page gave, and the weather reply opened "That's the closest thing I have"
    # (2026-11-06). Only a figure no page holds any number of was made up.
    return kind == "figure" and bool(stated) and not any_on_a_page(stated, pages, timezone)


def any_on_a_page(wanted: set[str], pages: list[WebSearchHit], timezone: str | None = None) -> bool:
    """Whether some page holds one of the figures in ``wanted``."""
    for page in pages:
        text = page_text(page, timezone)
        if wanted & (figures(text) | converted_figures(text)):
            return True
    return False
