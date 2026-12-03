"""Whose weekday a saved fact keeps when its weekday and its date disagree: the user's.

A fact is read for weeks, so "Friday, December 10, 2026" (a Thursday) must not stand. But
the model counts the date and copies the weekday: "quiz next friday" written down as
"Friday, December 10, 2026" is a Friday the user named and a date the model miscounted.
The fact's quote, the user's own words, decides (review of #2767):

- the quote names the written weekday and no date: that weekday is the truth, and the date
  moves to the nearest one with it, at most three days away and never before today
  ("Friday, December 11, 2026"); "back monday" written "Monday, January 3, 2027" (a
  Sunday) moves one day, never six back into a past week;
- the quote names another weekday, or a weekday and the date (even "the 10th"): unclear,
  left as written;
- the quote names the date and no weekday: the weekday is the date's;
- the quote names neither: left as written.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from app.services.time.calendar_facts import names_date, rewrite_weekday_dates, weekdays_named

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
# The farthest a miscounted date moves to the weekday the user named.
_MOST_DAYS = 3


def settled_weekdays(text: str, quote: str, *, today: date | None = None) -> str:
    """``text`` with each disagreeing "Weekday, Month D, YYYY" settled by ``quote``.
    ``today``: the earliest date a moved date may land on (a day before the server's, so a
    user's timezone behind it is never refused)."""
    named = weekdays_named(quote)
    earliest = today or datetime.now(UTC).date() - timedelta(days=1)

    def choose(weekday: str, when: date) -> date | None:
        if named:
            if named != {weekday} or names_date(quote, when):
                return None
            return _nearest(when, _WEEKDAYS.index(weekday), earliest)
        return when if names_date(quote, when) else None

    return rewrite_weekday_dates(text, choose)


def _nearest(when: date, weekday: int, earliest: date) -> date | None:
    """The date nearest ``when`` with ``weekday``, at most three days off, never before
    ``earliest``; None when there is none."""
    shift = (weekday - when.weekday() + 7) % 7
    moved = when + timedelta(days=shift if shift <= _MOST_DAYS else shift - 7)
    return moved if moved >= earliest else None
