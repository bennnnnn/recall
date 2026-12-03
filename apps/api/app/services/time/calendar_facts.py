"""The calendar, read instead of counted: dates the user names, the coming week, weekday checks.

The model counts weekdays badly ("Christmas 2026 falls on a Monday"; it is a
Friday) and miscounts days ("what is Tuesday" on a Sunday got Wednesday the
21st). So the prompt states the facts and the reply is checked against them:

- every date the message names (``December 25``, ``3 March 2027``,
  ``2027-01-07``, a fixed-date holiday such as Christmas or Meskel) with its
  weekday, in the year the message means;
- today and the next fourteen days, for "Tuesday", "next Friday", "this weekend": a week
  alone left the second Thursday to count, and "next Thursday" said on a Thursday was
  written as December 11, a Friday, in an email to a teacher (maya#30, 2026-12-03);
- a reply's "Weekday, Month D, YYYY" corrected before it is saved.

Holidays whose date moves (Easter, Ramadan) are not here: a search finds them.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime, timedelta

from app.services.time.calendar_dates import YEAR_SUFFIX, read_dates

# Fixed-date days people ask about by name, as (month, day).
_HOLIDAYS = {
    "new year's day": (1, 1),
    "new years day": (1, 1),
    "new year's eve": (12, 31),
    "new years eve": (12, 31),
    "valentine's day": (2, 14),
    "valentines day": (2, 14),
    "international women's day": (3, 8),
    "earth day": (4, 22),
    "labour day": (5, 1),
    "labor day in ethiopia": (5, 1),
    "independence day": (7, 4),
    "fourth of july": (7, 4),
    "halloween": (10, 31),
    "christmas eve": (12, 24),
    "christmas": (12, 25),
    "boxing day": (12, 26),
    "ethiopian christmas": (1, 7),
    "genna": (1, 7),
    "timkat": (1, 19),
    "adwa victory day": (3, 2),
    "adwa day": (3, 2),
    "meskel": (9, 27),
    "ethiopian new year": (9, 11),
    "enkutatash": (9, 11),
}
_HOLIDAY_NAMES = "|".join(re.escape(name) for name in sorted(_HOLIDAYS, key=len, reverse=True))
_HOLIDAY = re.compile(rf"\b({_HOLIDAY_NAMES})\b{YEAR_SUFFIX}", re.IGNORECASE)
# "May" and "March" are words too: "a 5 may be wrong" names no date. Day first
# ("5 May"), they count only capitalised or with a year.
_WORD_MONTHS = frozenset({"may", "mar", "march"})
_YEAR_WORD = re.compile(r"\b(this|next|last)\s+year\b", re.IGNORECASE)
_LOOSE_YEAR = re.compile(r"\b(?:in|of)\s+((?:19|20)\d\d)\b")
_MAX_FACTS = 6


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _meant_year(text: str, today: date, month: int, day: int, stated: int | None) -> int:
    """The year a date means: stated, "this/next/last year", or its next occurrence."""
    if stated is not None:
        return stated
    loose = _LOOSE_YEAR.search(text)
    if loose:
        return int(loose.group(1))
    word = _YEAR_WORD.search(text)
    if word:
        return today.year + {"this": 0, "next": 1, "last": -1}[word.group(1).lower()]
    upcoming = _safe_date(today.year, month, day)
    return today.year if upcoming is None or upcoming >= today else today.year + 1


def _enkutatash_day(year: int) -> int:
    # Ethiopian New Year is September 12 in the Gregorian year before a leap year.
    following = year + 1
    return 12 if following % 4 == 0 and (following % 100 or following % 400 == 0) else 11


def named_dates(text: str, today: date) -> list[tuple[str, date]]:
    """Each date the text names, with the words that named it, first mention first."""
    found: list[tuple[int, str, date]] = []
    for named in read_dates(text):
        word = (named.month_word or "").rstrip(".")
        ambiguous = word.lower() in _WORD_MONTHS and word.islower()
        if named.form == "day_month" and ambiguous and named.year is None:
            continue
        year = _meant_year(text, today, named.month, named.day, named.year)
        when = _safe_date(year, named.month, named.day)
        if when is not None:
            found.append((named.start, named.text, when))
    for match in _HOLIDAY.finditer(text):
        name = match.group(1).lower()
        month, day = _HOLIDAYS[name]
        stated = match.group("year")
        year = _meant_year(text, today, month, day, int(stated) if stated else None)
        if name in {"ethiopian new year", "enkutatash"}:
            day = _enkutatash_day(year)
        when = _safe_date(year, month, day)
        if when is not None:
            found.append((match.start(), match.group(1), when))
    seen: set[date] = set()
    ordered: list[tuple[str, date]] = []
    for _start, label, when in sorted(found):
        if when not in seen:
            seen.add(when)
            ordered.append((label, when))
    return ordered[:_MAX_FACTS]


def _written(when: date) -> str:
    return f"{when.strftime('%A')}, {when.strftime('%B')} {when.day}, {when.year}"


# Two weeks ahead: "next Thursday" and "the Friday after" are read, never counted.
_DAYS_AHEAD = 14


def _listed(day: datetime, year: int, offset: int) -> str:
    """A day as listed, "Friday December 4 (tomorrow)", with its year when not this one."""
    listed = f"{day.strftime('%A')} {day.strftime('%B')} {day.day}"
    if day.year != year:
        listed += f", {day.year}"
    return f"{listed} (tomorrow)" if offset == 1 else listed


def calendar_lines(now: datetime, message: str | None = None) -> str:
    """Today and the next two weeks, then every date the message names, for the clock line.

    Per day, never per minute: the same text all day."""
    days = ", ".join(
        _listed(now + timedelta(days=offset), now.year, offset)
        for offset in range(1, _DAYS_AHEAD + 1)
    )
    lines = (
        f"The next {_DAYS_AHEAD} days: {days}. Read every weekday's date here, never count "
        "one: a weekday named alone is its first date in this list, and today's own weekday "
        "may mean today or a week on, so say which you take."
    )
    named = named_dates(message or "", now.date())
    if named:
        facts = "; ".join(f"{label} is {_written(when)}" for label, when in named)
        lines += f" Dates in this message (computed, use them): {facts}."
    return lines


# "**Monday**, December 25, 2026" is checked too: bold may wrap the weekday. A month may be
# short ("Friday, Dec 10, 2026", as memory's dates rule writes them) and a day ordinal
# ("Friday December 10th, 2026").
_WEEKDAY_DATE = re.compile(
    r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)(?:\*\*)?,?\s+"
    r"(?:\*\*)?(January|February|March|April|May|June|July|August|September|"
    r"October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.IGNORECASE,
)


# "Wednesday is Wednesday, November 4, 2026": a weekday the user named, restated as itself
# before its date (live, 2026-11-02). The date is what the sentence tells them.
_WEEKDAY_AS_ITSELF = re.compile(
    r"\b(?P<day>Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)(?P<bold>\*\*)?"
    r"(?P<verb>\s+(?:is|means|will be|would be|falls on|lands on)\s+)(?:the\s+)?(?P<open>\*\*)?"
    r"(?P=day)(?P<close>\*\*)?,?\s+(?=(?:\*\*)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|\d))",
    re.IGNORECASE,
)


# Which date a "Weekday, Month D, YYYY" means: the date to write, whose weekday is written
# with it, or None to leave the words as they are.
DateChoice = Callable[[str, date], date | None]


def correct_weekday_dates(text: str, *, said: str = "") -> str:
    """Replace a weekday that does not belong to the date written next to it, then say a
    weekday once: "Wednesday is Wednesday, November 4" reads "Wednesday is November 4". A
    date or weekday ``said`` (the user's own message) names is theirs to get wrong: it is
    left as written, as a saved fact's is (``memory.fact_dates``)."""
    named = weekdays_named(said)

    def choose(weekday: str, when: date) -> date | None:
        return None if weekday in named or names_date(said, when) else when

    return _WEEKDAY_AS_ITSELF.sub(_said_once, rewrite_weekday_dates(text, choose))


def names_date(said: str, when: date) -> bool:
    """``said`` names ``when``'s day: with its month ("December 10", "Dec 10th", "10 December")
    or as an ordinal alone ("the 10th", "friday the 10th")."""
    if not said:
        return False
    month = when.strftime("%B")
    short = re.escape(month[:3])
    day = rf"{when.day}(?:st|nd|rd|th)?"
    ordinal = rf"{when.day}(?:st|nd|rd|th)"
    pattern = rf"\b(?:{short}[a-z]*\.?\s+{day}|{day}\s+(?:of\s+)?{short}[a-z]*|{ordinal})\b"
    return re.search(pattern, said, re.IGNORECASE) is not None


def weekdays_named(said: str) -> set[str]:
    """The weekdays ``said`` names, lowercase ("friday")."""
    return {day.lower() for day in _WEEKDAY_WORD.findall(said or "")}


_WEEKDAY_WORD = re.compile(
    r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b", re.IGNORECASE
)


def rewrite_weekday_dates(text: str, choose: DateChoice) -> str:
    """Each "Weekday, Month D, YYYY" whose weekday is not its date's, rewritten as ``choose``
    says: the date to write (its weekday in the written one's case, the month as short or
    long as it was), or None to leave it."""

    def replace(match: re.Match[str]) -> str:
        weekday, month, day_raw, year_raw = match.group(1, 2, 3, 4)
        try:
            when = datetime.strptime(f"{month[:3]} {int(day_raw)} {int(year_raw)}", "%b %d %Y")
        except ValueError:
            return match.group(0)
        if when.strftime("%A").lower() == weekday.lower():
            return match.group(0)
        chosen = choose(weekday.lower(), when.date())
        if chosen is None:
            return match.group(0)
        return _written_as(match, chosen)

    return _WEEKDAY_DATE.sub(replace, text)


def _written_as(match: re.Match[str], when: date) -> str:
    """The match with ``when`` in place of its date, each part in the written form."""
    weekday, month = match.group(1), match.group(2)
    new_day = when.strftime("%A")
    new_day = new_day.lower() if weekday.islower() else new_day
    new_month = when.strftime("%B") if len(month) > 4 else when.strftime("%b")
    if len(month) == 4:  # "Sept"
        new_month = "Sept" if when.month == 9 else when.strftime("%b")
    new_month = new_month.lower() if month.islower() else new_month
    out = match.group(0)
    for start, end, value in sorted(
        (
            (match.start(4), match.end(4), str(when.year)),
            (match.start(3), match.end(3), str(when.day)),
            (match.start(2), match.end(2), new_month),
            (match.start(1), match.end(1), new_day),
        ),
        reverse=True,
    ):
        offset = match.start(0)
        out = out[: start - offset] + value + out[end - offset :]
    return out


def _said_once(match: re.Match[str]) -> str:
    # "is **Wednesday, November 4**": the bold opened on the repeated day belongs to the
    # date, so it stays when the day goes.
    reopen = "**" if match.group("open") and not match.group("close") else ""
    return f"{match.group('day')}{match.group('bold') or ''}{match.group('verb')}{reopen}"
