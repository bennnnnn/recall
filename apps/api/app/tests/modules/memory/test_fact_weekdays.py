"""A saved fact's weekday is the one its date has, and the extractor reads the week off a
calendar instead of counting it.

maya, live chat, 2026-12-03: "chem quiz next thursday" (December 10, 2026, a Thursday) came
back as "Friday, December 10" in a reply that listed what was known about her. Her saved
fact had the right day; a fact read for weeks must never carry a wrong one, and when its
weekday and date disagree, the user's own words say which is right.
"""

from __future__ import annotations

import re

import pytest

from app.modules.memory import llm as memory_llm
from app.modules.memory.schemas import MemoryFactOp

_QUIZ = "User has a chemistry quiz on {}"


@pytest.mark.parametrize(
    ("written", "quote", "saved"),
    [
        # The user gave the date and no weekday: the weekday is the date's.
        ("Friday, December 10, 2026", "chem quiz on december 10", "Thursday, December 10, 2026"),
        # The form memory's dates rule writes: a short month; an ordinal day.
        ("Friday, Dec 10, 2026", "quiz is dec 10th", "Thursday, Dec 10, 2026"),
        (
            "Friday December 10th, 2026",
            "the quiz on the 10th of december",
            "Thursday December 10th, 2026",
        ),
        # The user named the weekday: theirs is the truth, and the miscounted date moves to it
        # in the same week (review of #2767). The written case stays.
        ("Friday, December 10, 2026", "quiz next friday", "Friday, December 11, 2026"),
        ("friday, Dec 10, 2026", "on friday", "friday, Dec 11, 2026"),
        # Unclear or unsaid: left as written.
        ("Friday, December 10, 2026", "quiz thursday or friday", "Friday, December 10, 2026"),
        ("Friday, December 10, 2026", "quiz in a week", "Friday, December 10, 2026"),
        ("Friday, December 10, 2026", "", "Friday, December 10, 2026"),
        # Right already.
        ("Thursday, December 10, 2026", "quiz next thursday", "Thursday, December 10, 2026"),
    ],
)
def test_the_users_words_settle_a_disagreeing_weekday(written: str, quote: str, saved: str) -> None:
    op = MemoryFactOp.model_validate(
        {"op": "add", "confidence": 1.0, "text": _QUIZ.format(written), "quote": quote}
    )
    assert op.text == _QUIZ.format(saved)


def test_a_fact_with_no_date_is_unchanged() -> None:
    text = "User works at a bakery on weekends"
    op = MemoryFactOp.model_validate({"op": "add", "confidence": 1.0, "text": text})
    assert op.text == text


def test_a_delete_with_no_text_keeps_its_default() -> None:
    op = MemoryFactOp.model_validate({"op": "delete", "confidence": 1.0, "match_text": "x"})
    assert op.text == ""


def test_the_coming_days_each_carry_their_weekday() -> None:
    week = memory_llm.local_week("America/New_York")
    days = re.findall(r"(Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day [A-Z][a-z]+ \d{1,2}", week)
    assert len(days) >= 7


def test_the_dates_rule_carries_the_week_beside_today() -> None:
    rule = memory_llm._dates_rule("Thursday, Dec 3, 2026", "The next seven days: Friday X.")
    assert "Today is Thursday, Dec 3, 2026 for the user. The next seven days" in rule
    assert "The next seven days" not in memory_llm._dates_rule("Thursday, Dec 3, 2026")


def test_a_day_past_new_year_carries_its_year() -> None:
    """On December 28 a "Monday January 4" with no year was written down with this year's,
    and its weekday then corrected to fit the wrong year."""
    from datetime import datetime

    from app.services.time.calendar_facts import calendar_lines

    week = calendar_lines(datetime(2026, 12, 28, 9, 0))
    assert "Thursday December 31," in week and "Thursday December 31, 2026" not in week
    assert "Monday January 4, 2027" in week
