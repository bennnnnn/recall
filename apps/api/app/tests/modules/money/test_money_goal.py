"""A savings goal: a sum to have by a time, worked by the server (``catalog`` row ``goal``).

500-turn chat test (2026-12-03): "i wanna have 2000 saved by august … how much a month" got
"$400 a month" and "$2,000 ÷ 8 ≈ $250" in one reply, then "$800 to spare" where it is $1,200
(leo#22-23); "how much should we save each month to have like 20k in 2 years" a homework
layout (daniel#11); "how much i need per month to hit 3500" at 3% over 19 months the model's
own sums (aisha#50); a car saved for in cash a car loan's card (maya#64).
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.money.block import money_block
from app.modules.money.fence import calculator_fence
from app.modules.money.model_read import MoneyReading, StatedValue, read_money_chat, this_month
from app.modules.money.read import sized
from app.modules.money.read_check import Chat, _deadline_holds, checked_request
from app.modules.money.solve import work

_AUGUST = "i wanna have 2000 saved by august for when i transfer to asu, how much a month is that"
_HOUSE = "damn ok. so how much should we save each month to have like 20k in 2 years"
_TRIP = "sure rerun at 3% but tell me how much i need per month to hit 3500"


def _goal(lines: list[str], *values: tuple[str, float, str]) -> MoneyReading:
    return MoneyReading.model_validate(
        {
            "calculate": True,
            "product": "goal",
            "plain": True,
            "values": [{"name": n, "value": v, "quote": q} for n, v, q in values],
        }
    )


def _months_to_august() -> int:
    month = datetime.now(UTC).date().month
    return (8 - month) % 12 or 12


@pytest.mark.parametrize(
    ("lines", "values", "needed"),
    [
        # leo#22: by August, from this month.
        (
            [_AUGUST],
            (("goal", 2000, "2000"), ("months", _months_to_august(), "by august")),
            2000 / _months_to_august(),
        ),
        # daniel#11: 20k in 2 years, nothing said of interest.
        ([_HOUSE], (("goal", 20000, "20k"), ("years", 2, "2 years")), 20000 / 24),
        # aisha#50: 3500 in 19 months at 3%, as Excel works it.
        (
            ["summer 2028 is more like 19 months from now", _TRIP],
            (("goal", 3500, "3500"), ("rate", 3, "3%"), ("months", 19, "19 months")),
            180.10,
        ),
    ],
)
def test_a_goal_is_worked_from_the_users_words(
    lines: list[str], values: tuple[tuple[str, float, str], ...], needed: float
) -> None:
    request = checked_request(_goal(lines, *values), Chat(user_lines=lines, replies=[]))
    assert request is not None and request.product.key == "goal"
    worked = work(request, None)
    assert worked is not None
    assert worked.outputs["needed"] == pytest.approx(needed, abs=0.01)
    # Money put aside earns nothing unless the user says so, and the reply says it assumed so.
    assert ("rate" in worked.assumed) is ("rate" not in request.values)
    assert "monthly deposit needed" in money_block(request, worked, None)


def test_a_goal_s_card_is_the_server_s_formula() -> None:
    request = checked_request(
        _goal([_TRIP], ("goal", 3500, "3500"), ("rate", 3, "3%"), ("months", 19, "19 months")),
        Chat(user_lines=[_TRIP, "19 months"], replies=[]),
    )
    assert request is not None
    worked = work(request, None)
    assert worked is not None
    fence = calculator_fence(worked, None, "CAD")
    assert fence is not None
    card = json.loads(re.sub(r"^```calculator\n|\n```$", "", fence.strip()))
    assert card["product"] == "goal" and card["currency"] == "CAD"
    assert [control["name"] for control in card["controls"]] == ["goal", "start", "rate", "months"]
    assert card["readouts"][0]["name"] == "needed"


@pytest.mark.parametrize(
    "quote",
    [
        "by july",  # another month than the value
        "by august or september",  # two months
        "soon",
    ],
)
def test_a_deadline_must_hold_the_months(quote: str) -> None:
    line = f"i want 2000 saved {quote}"
    reading = _goal([line], ("goal", 2000, "2000"), ("months", _months_to_august(), quote))
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


def test_a_goal_with_no_sum_asks_for_it() -> None:
    line = "how much should i save each month for 2 years"
    request = checked_request(
        _goal([line], ("years", 2, "2 years")), Chat(user_lines=[line], replies=[])
    )
    assert request is not None and "goal" not in request.values
    assert work(request, None) is None
    # It keeps the term the user gave and asks for the goal alone (review of #2753).
    assert request.values == {"months": 24}
    assert sized(request) is False
    block = money_block(request, None, None)
    assert "goal" in block and "term" not in block


def test_a_start_past_the_goal_needs_nothing_and_earns_no_negative_interest() -> None:
    """Review of #2753: a start of 5,000 for a goal of 2,000 read "interest earned -$3,000"."""
    line = "i have 5000 saved, i want 2000 by august"
    for rate, quote in ((None, ""), (4, "4%")):
        values = [("goal", 2000, "2000"), ("start", 5000, "5000"), ("months", 8, "8 months")]
        if rate is not None:
            values.append(("rate", rate, quote))
        # The line says its rate only when the reading has it: a rate left out is no card.
        lines = [f"{line} over 8 months" + (" at 4%" if rate is not None else "")]
        request = checked_request(_goal(lines, *values), Chat(user_lines=lines, replies=[]))
        assert request is not None
        worked = work(request, None)
        assert worked is not None
        assert worked.outputs["needed"] == 0
        assert worked.outputs["interest"] is not None and worked.outputs["interest"] >= 0


@pytest.mark.parametrize(
    ("quote", "months", "holds"),
    [
        # From 3 December 2026 (review of #2753: the year and the wrap, pinned to a date).
        ("by june 2027", 6, True),
        ("by march", 3, True),
        ("by december 2026", 0, False),  # this month: no time to save
        ("by august", 8, True),
        ("by Sept", 9, True),
        ("by aug 2027", 8, True),
        ("by aug 2028", 8, False),
    ],
)
def test_a_deadline_counts_the_months_from_this_month(quote: str, months: int, holds: bool) -> None:
    item = StatedValue.model_validate({"name": "months", "value": months, "quote": quote})
    assert _deadline_holds(item, today=date(2026, 12, 3)) is holds


def test_the_read_counts_a_deadline_from_this_month() -> None:
    assert this_month(datetime(2026, 12, 3, tzinfo=UTC).date()) == "This month: December 2026."


async def test_the_read_is_told_this_month() -> None:
    """Review of #2753: every "by August" reading leans on the month the read is given."""
    call = AsyncMock(return_value=None)
    with (
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=False)),
        patch("app.gateways.structured_completion.complete_structured", call),
    ):
        await read_money_chat(Settings(), [], "2000 saved by august, how much a month")
    assert call.await_args is not None
    user = call.await_args.kwargs["messages"][1]["content"]
    assert user.startswith(this_month())


def test_a_year_is_read_only_after_its_month() -> None:
    """Review of #2753: "2000 saved by august" names a sum, never the year 2000."""
    item = StatedValue.model_validate(
        {"name": "months", "value": 8, "quote": "2000 saved by august"}
    )
    assert _deadline_holds(item, today=date(2026, 12, 3))


def test_a_goal_that_asks_how_long_is_left_to_the_reply() -> None:
    """Review of #2753: maya#64 ("120 a weekend … how long till i can buy it") read as a goal
    with no time to save it in asks how long; the card answers what to put away, so the
    reply's model answers, and the block never asks the user for the term they asked about."""
    line = "i have 1800 rn and i want like a 6000 used car. how long till i can buy it"
    reading = _goal([line], ("goal", 6000, "6000"), ("start", 1800, "1800"))
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


def test_a_monthly_deposit_read_as_a_goal_is_savings_growing() -> None:
    """Live, 2026-12-03, after #2753: "save up … 780 a month at 4% for 24 months, how much
    will i have" was read as a goal with no sum, and the reply asked what the user saves
    toward. A deposit given is savings: its card works what the deposits grow to."""
    line = "i want to save up. if i put 780 a month at 4% for 24 months how much will i have"
    reading = _goal(
        [line],
        ("deposit", 780, "780 a month"),
        ("rate", 4, "at 4%"),
        ("months", 24, "for 24 months"),
    )
    request = checked_request(reading, Chat(user_lines=[line], replies=[]))
    assert request is not None and request.product.key == "savings"
    assert request.values == {"deposit": 780, "rate": 4, "years": 2}


def test_a_goal_named_beside_a_deposit_asks_how_long() -> None:
    """Review of #2758: "how long till i can buy it" with a goal and a deposit is no savings
    card of 10 years. Round 2 (2026-12-06, kebede#76): it is the time to reach the goal, which
    the server works (``goal_time``): 4,200 left at 300 a month is 14 deposits."""
    line = (
        "i have 1800 and want a 6000 car, i can put 300 a month aside, how long till i can buy it"
    )
    reading = _goal(
        [line], ("goal", 6000, "6000"), ("start", 1800, "1800"), ("deposit", 300, "300 a month")
    )
    request = checked_request(reading, Chat(user_lines=[line], replies=[]))
    assert request is not None and request.product.key == "goal_time"
    assert request.values == {"goal": 6000, "start": 1800, "deposit": 300}
    worked = work(request, None)
    assert worked is not None and worked.outputs["months"] == 14


def test_a_deposit_with_no_term_asks_how_long() -> None:
    """Review of #2758: "300 a month aside for a car, how long" is no 10-year savings card."""
    line = "i can put 300 a month aside for a car, how long till i can buy it"
    reading = _goal([line], ("deposit", 300, "300 a month"))
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None
