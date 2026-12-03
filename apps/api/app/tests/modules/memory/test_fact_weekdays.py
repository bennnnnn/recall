"""A saved fact's weekday is the one its date has, and the extractor reads the week off a
calendar instead of counting it.

maya, live chat, 2026-12-03: "chem quiz next thursday" (December 10, 2026, a Thursday) came
back as "Friday, December 10" in a reply that listed what was known about her. Her saved
fact had the right day; a fact read for weeks must never carry a wrong one.
"""

from __future__ import annotations

import re

import pytest

from app.modules.memory import llm as memory_llm
from app.modules.memory.schemas import MemoryFactOp


@pytest.mark.parametrize(
    ("written", "saved"),
    [
        (
            "User has a chemistry quiz on Friday, December 10, 2026",
            "User has a chemistry quiz on Thursday, December 10, 2026",
        ),
        (
            "User has a chemistry quiz on Thursday, December 10, 2026",
            "User has a chemistry quiz on Thursday, December 10, 2026",
        ),
        ("User works at a bakery on weekends", "User works at a bakery on weekends"),
    ],
)
def test_a_fact_keeps_the_weekday_its_date_has(written: str, saved: str) -> None:
    op = MemoryFactOp.model_validate({"op": "add", "confidence": 1.0, "text": written})
    assert op.text == saved


def test_a_delete_with_no_text_keeps_its_default() -> None:
    op = MemoryFactOp.model_validate({"op": "delete", "confidence": 1.0, "match_text": "x"})
    assert op.text == ""


def test_the_week_names_seven_days_each_with_its_weekday() -> None:
    week = memory_llm.local_week("America/New_York")
    days = re.findall(r"(Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day [A-Z][a-z]+ \d{1,2}", week)
    assert len(days) == 7


def test_the_dates_rule_carries_the_week_beside_today() -> None:
    rule = memory_llm._dates_rule("Thursday, Dec 3, 2026", "The next seven days: Friday X.")
    assert "Today is Thursday, Dec 3, 2026 for the user. The next seven days" in rule
    assert "The next seven days" not in memory_llm._dates_rule("Thursday, Dec 3, 2026")
