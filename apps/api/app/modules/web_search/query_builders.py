"""Build Tavily/DuckDuckGo queries from user text."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

# The class itself, for reading a page's date: tests stand a clock in for ``datetime``.
from datetime import datetime as _moment

from app.gateways.web_search_gateway import WebSearchHit
from app.modules.web_search.patterns import (
    _NEWS,
)
from app.services.time import time_context as time_context_service


def is_current_news_request(text: str) -> bool:
    topical_update = re.search(
        r"\b(?:news|headlines?|stories|developments?|updates?|current events|happening)\b",
        text,
        re.IGNORECASE,
    )
    return bool(
        (_NEWS.search(text) or topical_update)
        and re.search(r"\b(?:today|current|latest|right now)\b", text, re.IGNORECASE)
    )


def is_news_today_request(text: str) -> bool:
    """Return whether the user explicitly constrained news to this day."""
    topical_update = re.search(
        r"\b(?:news|headlines?|stories|developments?|updates?|current events|happening)\b",
        text,
        re.IGNORECASE,
    )
    return bool(
        (_NEWS.search(text) or topical_update)
        and re.search(r"\b(?:today|right now)\b", text, re.IGNORECASE)
    )


# An ask for the news itself, and how far back it reaches: today's ("today", "breaking") or
# the latest ("latest", "top", "what's going on"). Only these search news pages alone:
# "What's new in the latest iPhone?" and "What's happening in Chicago today?" want release
# notes and event calendars from the general search (review of #2885), and "What is the top
# breaking news?" named none of today, current or latest (jordan#114).
_THE_NEWS = re.compile(r"\b(?:news|headlines?|top stories)\b", re.IGNORECASE)
_NEWS_TODAY = re.compile(r"\b(?:today|tonight|right now|breaking)\b", re.IGNORECASE)
_NEWS_LATEST = re.compile(
    r"\b(?:latest|current|recent|this week|top|big(?:gest)?|going on|happening)\b",
    re.IGNORECASE,
)


def news_range_of(text: str) -> str | None:
    """Tavily's news range for an ask for the news itself ("day" or "week"), else None."""
    if not _THE_NEWS.search(text):
        return None
    if _NEWS_TODAY.search(text):
        return "day"
    return "week" if _NEWS_LATEST.search(text) else None


def _today_date_markers(now: datetime) -> set[str]:
    """Padded and unpadded labels: `October 01 2026` and `October 1 2026`."""
    raw = (
        now.strftime("%Y-%m-%d"),
        now.strftime("%B %d, %Y"),
        now.strftime("%B %d %Y"),
        now.strftime("%B %d"),
        now.strftime("%b %d, %Y"),
        now.strftime("%b %d"),
    )
    markers: set[str] = set()
    for item in raw:
        folded = item.casefold()
        markers.add(folded)
        markers.add(folded.replace(" 0", " "))
    return markers


def _blob_has_date_marker(blob: str, marker: str) -> bool:
    """`October 1` must not match `October 15`."""
    start = 0
    while True:
        at = blob.find(marker, start)
        if at < 0:
            return False
        end = at + len(marker)
        if end >= len(blob) or not blob[end].isdigit():
            return True
        start = at + 1


def without_today_date(query: str, user_timezone: str | None) -> str:
    """``query`` without the date of today closing it, for a search the provider already keeps
    to the last day's or week's news. The turn's read ends its query with the day it is about
    ("… Sunday December 6 2026", ``read_day``), and those words found pages about the date:
    "December 6" topic pages and a date-named clickbait store beside the day's roundups for
    "What is the top breaking news?" (WS-F live replay, 2026-12-06). Only a closing date
    goes: "Cyber Monday news" on a Monday and "Sunday Night Football" keep their words."""
    now = datetime.now(time_context_service.resolve_timezone(user_timezone))
    dates = "|".join(
        re.escape(marker).replace(r"\ ", r",?\s+")
        for marker in sorted(_today_date_markers(now), key=len, reverse=True)
    )
    weekday = re.escape(now.strftime("%A"))
    closing = re.compile(
        rf"(?:\s+(?:on|for))?(?:\s*,?\s*\b{weekday},?)?\s*\b(?:{dates})(?:st|nd|rd|th)?(?:,?\s+{now.year})?\W*$",
        re.IGNORECASE,
    )
    left = closing.sub("", query).strip()
    return left or query


# Today's news, by its publication: the last day's, whatever the user's clock. At 1:30 on a
# Sunday in Chicago, Saturday evening's stories are the news, and none was published "today".
_TODAY_NEWS = timedelta(days=1)


def _published_within(published: str, now: datetime, span: timedelta) -> bool:
    try:
        moment = _moment.fromisoformat(published)
    except ValueError:
        return False
    if moment.tzinfo is None:
        # A day alone: today's or yesterday's.
        return now.date() - moment.date() <= span
    return now - moment <= span


def filter_hits_to_today(hits: list[WebSearchHit], user_timezone: str | None) -> list[WebSearchHit]:
    """Keep only current-news hits published in the last day, or that name today's date."""
    tz = time_context_service.resolve_timezone(user_timezone)
    now = datetime.now(tz)
    markers = _today_date_markers(now)
    return [
        hit
        for hit in hits
        if _published_within(hit.published, now, _TODAY_NEWS)
        or any(
            _blob_has_date_marker(f"{hit.title} {hit.snippet}".casefold(), marker)
            for marker in markers
        )
    ]


# "near me" becomes "near <place>"; "my location" becomes the place itself.
_LOCATION_PHRASES = (
    (r"\b(?:near|close to)\s+me\b|\bnearby\b|\baround here\b", "near {loc}"),
    (r"\b(?:my|current|the user'?s)\s+(?:current\s+)?location\b", "{loc}"),
)


def anchor_to_location(query: str, location: str | None) -> str:
    """``coffee near me`` with a saved place is ``coffee near Westlands, Nairobi``.

    A search engine has no idea where "me" or "here" is: it answered with New
    York cafés and Milwaukee weather. The place replaces those words, or is
    appended when the query names no part of it ("Westlands Nairobi" does).
    """
    loc = (location or "").strip()
    if not loc:
        return query
    anchored = query
    for pattern, replacement in _LOCATION_PHRASES:
        anchored = re.sub(pattern, replacement.format(loc=loc), anchored, flags=re.I)
    parts = [part.strip().lower() for part in loc.split(",") if len(part.strip()) > 2]
    if not any(part in anchored.lower() for part in parts):
        anchored = f"{anchored} {loc}"
    return anchored
