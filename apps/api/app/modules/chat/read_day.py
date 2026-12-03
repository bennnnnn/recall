"""The day a turn's read says a live answer is about, and the query dated with it.

The read's model wrote "weather in Paris today" for today's weather, and the pages found held
this minute's conditions and old months' forecasts, never the day's high and low (QA walk,
2026-12-02). Asked to number the days, it put this weekend five days on. So it names the day
("today", "tomorrow", a weekday) and the server, which knows the user's calendar, writes the
date (``turn_decision._dated``).
"""

from __future__ import annotations

from datetime import date, timedelta

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
# What a read's ``day`` may be, from the user's today on: a weekday is its next one.
DAYS = ("today", "tomorrow", *WEEKDAYS)


def dated_query(query: str, day: str, today: date, limit: int) -> str:
    """``query`` naming the date of ``day`` (one of ``DAYS``), counted from ``today``, in at
    most ``limit`` characters: the query is cut to make room for the date."""
    if day in ("today", "tomorrow"):
        ahead = 0 if day == "today" else 1
    else:
        ahead = (WEEKDAYS.index(day) - today.weekday()) % 7
    when = today + timedelta(days=ahead)
    suffix = f" {when:%A %B} {when.day} {when.year}"
    return f"{query.strip()[: limit - len(suffix)].rstrip()}{suffix}"
