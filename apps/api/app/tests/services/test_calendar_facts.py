"""The calendar is read, not counted: named dates, the coming week, weekday checks."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.services.time.calendar_facts import calendar_lines, correct_weekday_dates, named_dates

_TODAY = date(2026, 10, 18)  # a Sunday


@pytest.mark.parametrize(
    "text, expected",
    [
        # "Christmas this year falls on a Monday" (a Friday) started this.
        ("what day of the week is christmas this year", date(2026, 12, 25)),
        ("christmas next year", date(2027, 12, 25)),
        ("what day was christmas last year", date(2025, 12, 25)),
        # No year: the next time the date comes round.
        ("is my birthday on March 3 a weekend?", date(2027, 3, 3)),
        ("is december 25th on a weekday", date(2026, 12, 25)),
        ("pay rent on oct 31", date(2026, 10, 31)),
        # Any order and form.
        ("what day was July 4, 1976", date(1976, 7, 4)),
        ("I was born on 5 May 1990", date(1990, 5, 5)),
        ("the 3rd of march 2027", date(2027, 3, 3)),
        ("what day is 2027-01-07", date(2027, 1, 7)),
        ("what day is valentines day", date(2027, 2, 14)),
        ("when is meskel this year", date(2026, 9, 27)),
        ("ethiopian new year 2026", date(2026, 9, 11)),
        # Enkutatash is September 12 in the year before a Gregorian leap year.
        ("enkutatash 2027", date(2027, 9, 12)),
        ("enkutatash 2023", date(2023, 9, 12)),
    ],
)
def test_named_dates_reads_the_date_the_message_means(text: str, expected: date) -> None:
    assert [when for _label, when in named_dates(text, _TODAY)] == [expected]


@pytest.mark.parametrize(
    "text",
    ["what is 2 + 2", "may i ask something", "march on, team", "a 5 may be wrong", "february"],
)
def test_named_dates_finds_no_date_in_ordinary_words(text: str) -> None:
    assert named_dates(text, _TODAY) == []


def test_named_dates_lists_each_date_once_in_order() -> None:
    found = named_dates("from Dec 24 to christmas and new year's day", _TODAY)
    assert [when for _label, when in found] == [
        date(2026, 12, 24),
        date(2026, 12, 25),
        date(2027, 1, 1),
    ]


def test_calendar_lines_gives_two_weeks_and_the_named_dates() -> None:
    lines = calendar_lines(datetime(2026, 10, 18, 14, 0), "what day is christmas")
    assert lines.startswith("The next 14 days: Monday October 19 (tomorrow), Tuesday October 20,")
    assert "Sunday November 1." in lines
    assert "christmas is Friday, December 25, 2026" in lines
    assert "Dates in this message" not in calendar_lines(datetime(2026, 10, 18), "hello")


@pytest.mark.parametrize(
    "text, fixed",
    [
        ("It is Monday, December 25, 2026.", "It is Friday, December 25, 2026."),
        (
            "Christmas falls on **Monday**, December 25, 2026.",
            "Christmas falls on **Friday**, December 25, 2026.",
        ),
        ("Today is Sunday, October 18, 2026.", "Today is Sunday, October 18, 2026."),
    ],
)
def test_correct_weekday_dates_fixes_only_a_wrong_weekday(text: str, fixed: str) -> None:
    assert correct_weekday_dates(text) == fixed


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # Live, 2026-11-02, confirming a reminder for "Wednesday at 7pm".
        (
            "Wednesday is Wednesday, November 4, 2026, so I'll set it for 7:00 PM that day.",
            "Wednesday is November 4, 2026, so I'll set it for 7:00 PM that day.",
        ),
        ("**Friday** is **Friday**, November 6.", "**Friday** is November 6."),
        # The bold opened on the repeated day is the date's: it stays.
        (
            "Wednesday is **Wednesday, November 4, 2026**.",
            "Wednesday is **November 4, 2026**.",
        ),
        ("Next Monday is Monday Nov 9.", "Next Monday is Nov 9."),
        ("Saturday falls on Saturday, 7 November.", "Saturday falls on 7 November."),
        # A wrong weekday is corrected first, then said once.
        ("Wednesday is Thursday, November 4, 2026.", "Wednesday is November 4, 2026."),
        # Anything else is left as written.
        (
            "The meeting is Wednesday, November 4, 2026.",
            "The meeting is Wednesday, November 4, 2026.",
        ),
        ("Monday is Monday. Tuesday is busy.", "Monday is Monday. Tuesday is busy."),
        ("Wednesday is Friday's day off.", "Wednesday is Friday's day off."),
    ],
)
def test_a_weekday_is_never_restated_as_itself(text: str, said: str) -> None:
    assert correct_weekday_dates(text) == said


@pytest.mark.parametrize(
    "message, listed",
    [
        # maya#13: "chem quiz thursday" said on Thursday, December 3 became "tomorrow".
        (
            "ty!! ngl im kinda stressed tho bc i also have a chem quiz thursday and volleyball "
            "practice every day till 6 and i work at the bakery sat. how do i fit studying in",
            "Friday December 4 (tomorrow)",
        ),
        # maya#30: "next thursday" was written as December 11, a Friday.
        (
            "can u help me write an email to my chem teacher mr patel asking if i can take the "
            "quiz next thursday at lunch instead bc we have an away game that day",
            "Thursday December 10, Friday December 11",
        ),
    ],
)
def test_the_calendar_reads_the_weekdays_the_live_test_miscounted(
    message: str, listed: str
) -> None:
    lines = calendar_lines(datetime(2026, 12, 3, 8, 40), message)
    assert listed in lines
    assert "Thursday December 17" in lines


def test_a_date_in_the_next_year_carries_its_year() -> None:
    lines = calendar_lines(datetime(2026, 12, 24, 9, 0))
    assert "Thursday December 31, Friday January 1, 2027," in lines


def test_a_reply_quoting_the_users_own_date_is_left_as_written() -> None:
    """A date the user wrote is theirs (review of #2767): only dates they did not write are
    corrected, each weekday in its own case."""
    reply = "Your quiz is Friday, December 10, 2026. See you friday, dec 17, 2026."
    said = "my quiz is on december 10"
    assert correct_weekday_dates(reply, said=said) == (
        "Your quiz is Friday, December 10, 2026. See you thursday, dec 17, 2026."
    )


def test_a_reply_keeps_a_weekday_the_user_named() -> None:
    """The user named the weekday this turn: the reply's is not moved to the date's."""
    reply = "Sure, Friday, December 10, 2026 works."
    assert correct_weekday_dates(reply, said="can we do it friday") == reply
