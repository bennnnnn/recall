"""Money asks the first cards did not cover, worked by the server (round 2 live chat, 2026-12-06).

Each case is a real turn's words: a savings goal's time read as a start balance (kebede#76-78,
jordan#94), an extra payment the reply guessed at (jordan#10-11), a total with a down payment
that left it out (jordan#7), two loans compared with the reply's own sums (jordan#155) and a
savings plan in euros whose totals the reply got wrong (sofia#60-63). The model reads the
chat; every value is held to the user's words; the server works every number.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping
from dataclasses import replace

import pytest

from app.core.config import Settings
from app.modules.money.block import MONEY_NO_INVENTED_SUM, money_block
from app.modules.money.catalog import product
from app.modules.money.fence import calculator_fence
from app.modules.money.model_read import MoneyReading
from app.modules.money.read import read_money_request
from app.modules.money.read_check import Chat, checked_request
from app.modules.money.service import MoneyTurn, finish_money_reply
from app.modules.money.solve import output_value, work

_LAPTOP = (
    "lol no dares. i wanna save for a laptop, its 45000 birr. i can save 3500 birr a month, "
    "bank gives 7% interest per year. how long"
)
_CAR = (
    "ok ur not completely mid. im saving for a used car btw, like 9k. if i put 2k down and take "
    "a loan for the rest at 7.5% for 4 years whats my monthly"
)
_EXTRA = "ok so how much would i actually save w the extra 50"
_COMPARE = "bored. compare a 3yr loan vs 5yr loan on 8k at 8% for me, which is smarter"
_PISO = (
    "quiero ahorrar para la entrada de un piso en madrid. necesito unos 40.000 euros, ahora "
    "tengo 8.000 ahorrados y puedo meter 600 al mes. cuánto tardo?"
)


def _reading(product_key: str, *values: tuple[str, float, str], by: str = "user") -> MoneyReading:
    return MoneyReading.model_validate(
        {
            "calculate": True,
            "product": product_key,
            "plain": True,
            "values": [{"name": n, "value": v, "quote": q, "from": by} for n, v, q in values],
        }
    )


def _card(values: Mapping[str, float], key: str) -> dict[str, float | None]:
    """Each output of ``key`` at ``values``, as the card's trees work it."""
    return {
        item.name: output_value(item.expression, dict(values)) for item in product(key).outputs_at()
    }


# --- A savings goal: how long, never a start balance -------------------------------------


def test_the_word_rule_reads_no_start_from_a_price_beside_a_deposit() -> None:
    """kebede#76: the laptop's price was the savings card's starting amount."""
    assert read_money_request(_LAPTOP) is None
    kept = read_money_request("I have $5,000 in savings and deposit $200 a month at 4%")
    assert kept is not None and kept.values["start"] == 5000 and kept.values["deposit"] == 200


@pytest.mark.parametrize("product_key", ["goal", "goal_time"])
def test_a_goal_with_a_deposit_and_no_time_is_worked_as_how_long(product_key: str) -> None:
    """kebede#76: "12.2 months" and then "you have enough after 12 months" (#77); the 13th
    deposit reaches 45,000, and after 12 the balance is 43,374.05."""
    reading = _reading(
        product_key,
        ("goal", 45000, "45000 birr"),
        ("deposit", 3500, "3500 birr a month"),
        ("rate", 7, "7% interest per year"),
    )
    request = checked_request(reading, Chat(user_lines=[_LAPTOP], replies=[]))
    assert request is not None and request.product.key == "goal_time"
    assert request.currency == "ETB"
    worked = work(request, None)
    assert worked is not None
    assert worked.outputs["months"] == 13
    assert round(worked.outputs["balance"] or 0, 2) == 47127.06
    assert round(worked.outputs["before"] or 0, 2) == 43374.05
    assert worked.outputs["deposited"] == 45500
    block = money_block(request, worked, None)
    assert "monthly deposits until the goal is reached 13" in block
    assert "balance a month before, still short of the goal 43,374.05" in block
    card = json.loads((calculator_fence(worked, None, "ETB") or "")[len("```calculator\n") : -4])
    assert card["product"] == "goal_time"
    assert [item["name"] for item in card["readouts"]] == ["months", "deposited", "balance"]


def test_a_later_line_asking_about_12_months_keeps_the_goal() -> None:
    """kebede#77: "after 12 months do i have enough or not": the read's term is no term of a
    goal reached by deposits; the block answers it from the month before."""
    lines = [_LAPTOP, "so 12 months or 13? after 12 months do i have enough or not"]
    reading = _reading(
        "goal_time",
        ("goal", 45000, "45000 birr"),
        ("deposit", 3500, "3500 birr a month"),
        ("rate", 7, "7% interest per year"),
        ("months", 12, "12 months"),
    )
    request = checked_request(reading, Chat(user_lines=lines, replies=[]))
    assert request is not None and request.product.key == "goal_time"
    assert "months" not in request.values


def test_a_spanish_goal_in_euros_counts_whole_deposits() -> None:
    """sofia#60-61: 32.000 € left at 600 € a month is 54 deposits (53,3 is no "53 y medio"),
    at 800 € 40; and both put in the same 32.000 €, never "8.000 € menos"."""
    lines = [_PISO, "¿Puedo subir el ahorro a 800€?"]
    for deposit, quote, months, deposited in (
        (600, "600 al mes", 54, 40400),
        (800, "800€", 40, 40000),
    ):
        reading = _reading(
            "goal_time",
            ("goal", 40000, "40.000 euros"),
            ("start", 8000, "8.000 ahorrados"),
            ("deposit", deposit, quote),
        )
        request = checked_request(reading, Chat(user_lines=lines, replies=[]))
        assert request is not None and request.currency == "EUR"
        worked = work(request, None)
        assert worked is not None
        assert worked.outputs["months"] == months
        assert worked.outputs["deposited"] == deposited
        assert "rate" in worked.assumed  # put aside, it earns nothing unless said


def test_a_comparison_of_deposits_works_both_in_euros() -> None:
    line = "¿qué es mejor para llegar a 40.000 €, ahorrar 600 o 800 al mes? tengo 8.000 ahorrados"
    reading = _reading(
        "goal_time",
        ("goal", 40000, "40.000 €"),
        ("start", 8000, "8.000 ahorrados"),
        ("deposit", 600, "600"),
        ("deposit", 800, "800 al mes"),
    )
    request = checked_request(reading, Chat(user_lines=[line], replies=[]))
    assert request is not None and request.versus is not None
    first, second = work(request, None), work(request.versus, None)
    assert first is not None and second is not None
    block = money_block(request, first, None, versus=second)
    assert "monthly deposits until the goal is reached 54" in block
    assert "monthly deposits until the goal is reached 40" in block


def test_a_goal_reached_already_needs_no_deposit() -> None:
    reading = _reading(
        "goal_time", ("goal", 3000, "3000"), ("start", 4000, "4000"), ("deposit", 100, "100")
    )
    line = "i have 4000 and want 3000, i save 100 a month, how long"
    request = checked_request(reading, Chat(user_lines=[line], replies=[]))
    assert request is not None
    worked = work(request, None)
    assert worked is not None and worked.outputs["months"] == 0
    assert worked.outputs["before"] is None
    assert "a month before" not in money_block(request, worked, None)


def test_a_goal_with_no_deposit_ever_reaches_nothing() -> None:
    values = {"goal": 1000, "start": 0, "deposit": 0, "rate": 0}
    assert _card(values, "goal_time")["months"] is None


# --- An extra paid each month: the user's own sum, worked to the cent ---------------------


def _schedule(amount: float, rate: float, payment: float) -> tuple[int, float, float]:
    """Payments, interest and the last payment of a loan paid ``payment`` a month, by hand."""
    r = rate / 1200
    balance, months, paid, last = amount, 0, 0.0, 0.0
    while balance > 1e-9:
        balance *= 1 + r
        last = min(payment, balance)
        balance -= last
        paid += last
        months += 1
    return months, paid - amount, last


def test_an_extra_the_user_states_is_worked_to_the_cent() -> None:
    """jordan#10-11: "roughly $250 to $270 ... about 9 months", then "about 39 months" and
    "roughly $870" defended; it is 36 payments, $832.38 of interest and $291.73 saved."""
    lines = [_CAR, "anyway can i pay it off early and save", _EXTRA]
    reading = _reading(
        "car",
        ("price", 9000, "like 9k"),
        ("down", 2000, "2k down"),
        ("rate", 7.5, "7.5%"),
        ("years", 4, "4 years"),
        ("extra", 50, "the extra 50"),
    )
    request = checked_request(reading, Chat(user_lines=lines, replies=[]))
    assert request is not None and request.product.key == "extra"
    assert request.values == {"extra": 50, "amount": 7000, "rate": 7.5, "months": 48}
    worked = work(request, None)
    assert worked is not None
    months, interest, last = _schedule(7000, 7.5, (worked.outputs["required"] or 0) + 50)
    assert worked.outputs["months"] == months == 36
    assert round(worked.outputs["interest"] or 0, 2) == round(interest, 2) == 832.38
    assert round(worked.outputs["saved"] or 0, 2) == 291.73
    assert round(worked.outputs["last"] or 0, 2) == round(last, 2)
    block = money_block(request, worked, None)
    assert "interest saved by the extra 291.73" in block
    assert calculator_fence(worked, None, "USD") is not None


@pytest.mark.parametrize(
    ("amount", "rate", "months", "extra"),
    [(8000, 8, 36, 50), (300000, 6.5, 360, 200), (20000, 6, 60, 100), (5000, 0, 24, 25)],
)
def test_the_extra_s_interest_is_its_schedule_s(
    amount: float, rate: float, months: int, extra: float
) -> None:
    values = {"amount": amount, "rate": rate, "months": months, "extra": extra}
    card = _card(values, "extra")
    count, interest, last = _schedule(amount, rate, (card["required"] or 0) + extra)
    assert card["months"] == count
    assert math.isclose(card["interest"] or 0, interest, abs_tol=0.005)
    assert math.isclose(card["last"] or 0, last, abs_tol=0.005)


def test_an_extra_only_a_reply_named_is_never_worked() -> None:
    """jordan#9: the reply's own "adding $50 a month" is no extra the user gave."""
    lines = [_CAR, "anyway can i pay it off early and save"]
    reading = _reading(
        "car",
        ("price", 9000, "like 9k"),
        ("down", 2000, "2k down"),
        ("rate", 7.5, "7.5%"),
        ("years", 4, "4 years"),
    )
    with_reply = reading.model_copy(
        update={
            "values": [
                *reading.values,
                *_reading("car", ("extra", 50, "adding $50 a month"), by="assistant").values,
            ]
        }
    )
    reply = "For example, adding $50 a month to your $169.25 payment would pay the loan off sooner."
    request = checked_request(with_reply, Chat(user_lines=lines, replies=[reply]))
    assert request is not None and request.product.key == "car"
    assert "extra" not in request.values


def test_every_money_reply_is_told_never_to_choose_a_sum() -> None:
    reading = _reading("loan", ("amount", 8000, "8k"), ("rate", 8, "8%"), ("years", 3, "3yr"))
    request = checked_request(reading, Chat(user_lines=[_COMPARE], replies=[]))
    assert request is not None
    worked = work(request, None)
    assert MONEY_NO_INVENTED_SUM in money_block(request, worked, None)


# --- A down payment: what the thing costs in all ------------------------------------------


def test_a_down_payment_is_added_to_what_the_car_costs() -> None:
    """jordan#7: "Total paid: $8,124.11, including the $2,000.00 down payment"; with it the
    car costs $10,124.11."""
    reading = _reading(
        "car",
        ("price", 9000, "like 9k"),
        ("down", 2000, "2k down"),
        ("rate", 7.5, "7.5%"),
        ("years", 4, "4 years"),
    )
    request = checked_request(reading, Chat(user_lines=[_CAR], replies=[]))
    assert request is not None
    worked = work(request, None)
    assert worked is not None
    block = money_block(request, worked, None)
    assert "total paid 8,124.11" in block
    assert "with it, the car costs 10,124.11 in all" in block


# --- Two options compared: both worked, the gap the server's -------------------------------


def _compared() -> tuple[MoneyReading, Chat]:
    reading = _reading(
        "loan",
        ("amount", 8000, "8k"),
        ("rate", 8, "8%"),
        ("years", 3, "3yr"),
        ("years", 5, "5yr"),
    )
    return reading, Chat(user_lines=[_COMPARE], replies=[])


def test_two_terms_compared_are_both_worked() -> None:
    """jordan#155: the reply's own $250.73 and $1,732.60 where they are $250.69 and
    $1,732.67."""
    request = checked_request(*_compared())
    assert request is not None and request.versus is not None
    assert request.values["years"] == 3 and request.versus.values["years"] == 5
    first, second = work(request, None), work(request.versus, None)
    assert first is not None and second is not None
    block = money_block(request, first, None, versus=second)
    assert "Results with term in years 3: monthly payment 250.69; total interest 1,024.87" in block
    assert "Results with term in years 5: monthly payment 162.21; total interest 1,732.67" in block
    assert "monthly payment 88.48 less; total interest 707.80 more" in block


async def test_a_comparison_gets_no_agreement_line() -> None:
    """Two payments stated are no misread of the card's one."""
    request = checked_request(*_compared())
    assert request is not None and request.versus is not None
    worked = work(request, None)
    assert worked is not None
    turn = MoneyTurn(request, worked, "", None, None)
    # The second option's payment alone: on a lone card (the first option, $250.69) it reads
    # as another loan worked, and the card's figures would open the reply.
    reply = "Stretch it out and the payment drops to $162.21 a month."
    alone = MoneyTurn(replace(request, versus=None), worked, "", None, None)
    lone = await finish_money_reply(alone, reply, Settings(_env_file=None))  # type: ignore[call-arg]
    assert lone.startswith("**The card's figures:**"), lone
    text = await finish_money_reply(turn, reply, Settings(_env_file=None))  # type: ignore[call-arg]
    assert "The card's figures" not in text
    assert re.search(r"```calculator\n", text)


@pytest.mark.parametrize(
    "values",
    [
        # Three options.
        (("years", 3, "3yr"), ("years", 5, "5yr"), ("years", 7, "7")),
        # Two values compared at once.
        (("years", 3, "3yr"), ("years", 5, "5yr"), ("rate", 8, "8%"), ("rate", 6, "6")),
    ],
)
def test_more_than_one_choice_compared_works_nothing(
    values: tuple[tuple[str, float, str], ...],
) -> None:
    line = "compare a 3yr vs 5yr vs 7 year loan on 8k at 8% or 6 percent"
    reading = _reading("loan", ("amount", 8000, "8k"), *values)
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


def test_a_sum_a_reply_named_that_the_user_says_again_is_theirs() -> None:
    """The money eval, 2026-12-06: the read marked "the extra 50" as the reply's (it named
    $50 first), and the extra was dropped; the user's own line says it."""
    lines = [_CAR, "anyway can i pay it off early and save", _EXTRA]
    reading = _reading(
        "car",
        ("price", 9000, "like 9k"),
        ("down", 2000, "2k down"),
        ("rate", 7.5, "7.5%"),
        ("years", 4, "4 years"),
    )
    extra = _reading("car", ("extra", 50, "extra 50"), by="assistant").values
    reply = "For example, adding $50 a month to your $169.25 payment would pay it off sooner."
    request = checked_request(
        reading.model_copy(update={"values": [*reading.values, *extra]}),
        Chat(user_lines=lines, replies=[reply]),
    )
    assert request is not None and request.product.key == "extra"
    assert request.values["extra"] == 50


def test_a_goal_with_no_monthly_deposit_is_left_to_the_reply() -> None:
    """The money eval (goal-like-01): "120 a weekend" is no monthly deposit; the time to the
    goal is the reply's, as before."""
    line = (
        "ok so im saving for a car. i have 1800 rn and i make like 120 a weekend at the bakery. "
        "i want like a 6000 used car. how long till i can buy it"
    )
    reading = _reading("goal_time", ("goal", 6000, "6000"), ("start", 1800, "1800 rn"))
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


def test_one_sum_read_as_two_values_is_no_request() -> None:
    """The after replay (smart-chat, jordan#94): "im at 1800" read as both the goal and the
    start worked a goal already reached; one sum said once is never two values."""
    line = "how much should i have saved by june if im at 1800 and saving 309 a month"
    reading = _reading(
        "goal_time", ("goal", 1800, "1800"), ("start", 1800, "at 1800"), ("deposit", 309, "309")
    )
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


# --- Review of #2878 ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lines", "values"),
    [
        # A down payment's percent read as a second rate, a line after the rate.
        (
            ["a car for 40k", "The interest is 6", "Down payment is 20 percent"],
            (("price", 40000, "40k"), ("rate", 6, "The interest is 6"), ("rate", 20, "20 percent")),
        ),
        # A change of mind is no comparison.
        (
            ["loan 8k at 8% for 3 years", "actually make it 5 years"],
            (
                ("amount", 8000, "8k"),
                ("rate", 8, "8%"),
                ("years", 3, "3 years"),
                ("years", 5, "5 years"),
            ),
        ),
    ],
)
def test_two_lines_values_for_one_slot_are_no_comparison(
    lines: list[str], values: tuple[tuple[str, float, str], ...]
) -> None:
    reading = _reading("car" if values[0][0] == "price" else "loan", *values)
    assert checked_request(reading, Chat(user_lines=lines, replies=[])) is None


def test_a_rate_a_reply_assumed_is_not_the_users_inside_another_number() -> None:
    """ "6%" inside the user's "16%" is no rate the user gave the car."""
    lines = ["my credit card charges 16%", "whats the monthly on a 20k car loan over 5 years"]
    reading = _reading("car", ("price", 20000, "20k"), ("years", 5, "5 years"))
    assumed = _reading("car", ("rate", 6, "6%"), by="assistant").values
    request = checked_request(
        reading.model_copy(update={"values": [*reading.values, *assumed]}),
        Chat(user_lines=lines, replies=["At 6% that's about $386.66 a month."]),
    )
    assert request is not None and "rate" not in request.values


def test_an_extra_a_reply_named_inside_a_bigger_sum_is_not_the_users() -> None:
    lines = ["8k loan at 8% for 3 years", "i have 500 spare"]
    reading = _reading("loan", ("amount", 8000, "8k"), ("rate", 8, "8%"), ("years", 3, "3 years"))
    extra = _reading("loan", ("extra", 50, "50"), by="assistant").values
    request = checked_request(
        reading.model_copy(update={"values": [*reading.values, *extra]}),
        Chat(user_lines=lines, replies=["Paying an extra 50 a month would help."]),
    )
    assert request is not None and "extra" not in request.values


def test_an_extra_with_no_rate_keeps_the_loans_own_card() -> None:
    """No average is looked up for the extra: with no rate said, the car loan stands."""
    lines = ["whats the monthly on a 20k car loan", "what if i pay an extra 50 a month"]
    reading = _reading("car", ("price", 20000, "20k"), ("extra", 50, "extra 50"))
    request = checked_request(reading, Chat(user_lines=lines, replies=[]))
    assert request is not None and request.product.key == "car"


def test_an_extra_with_no_term_assumes_the_loans_own() -> None:
    lines = ["a 20k car loan at 7%", "what if i pay an extra 50 a month"]
    reading = _reading("car", ("price", 20000, "20k"), ("rate", 7, "7%"), ("extra", 50, "extra 50"))
    request = checked_request(reading, Chat(user_lines=lines, replies=[]))
    assert request is not None and request.product.key == "extra"
    assert request.product.defaults == {"months": 60}
    worked = work(request, None)
    assert worked is not None and worked.values["months"] == 60


@pytest.mark.parametrize(
    ("values", "months", "last"),
    [
        ({"amount": 6000, "rate": 0, "months": 60, "extra": 50}, 40, 150),
        ({"amount": 12000, "rate": 0, "months": 24, "extra": 500}, 12, 1000),
    ],
)
def test_a_payoff_in_whole_payments_ends_on_a_full_one(
    values: dict[str, float], months: float, last: float
) -> None:
    card = _card(values, "extra")
    assert card["months"] == months and card["last"] == pytest.approx(last)


def test_two_terms_at_an_assumed_rate_are_no_comparison() -> None:
    """Each term has its own average: "300k mortgage, 15 vs 30 year" is the reply's."""
    line = "300k mortgage, 15 vs 30 year, what's the monthly"
    reading = _reading(
        "mortgage", ("price", 300000, "300k"), ("years", 15, "15"), ("years", 30, "30 year")
    )
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


def test_two_prices_beside_an_income_drop_neither() -> None:
    line = "I make 90k, can I afford a 300k or a 400k home?"
    reading = _reading(
        "afford", ("income", 90000, "90k"), ("price", 300000, "300k"), ("price", 400000, "400k")
    )
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


@pytest.mark.parametrize(
    "line",
    [
        "$5,000 in savings plus $200 monthly at 4% APY, how much will I have",
        "my savings account has $5,000 and I deposit $200 a month at 4%",
    ],
)
def test_a_sum_said_to_be_held_is_the_savings_start(line: str) -> None:
    request = read_money_request(line)
    assert request is not None and request.product.family == "savings"
    assert request.values["start"] == 5000 and request.values["deposit"] == 200


@pytest.mark.parametrize(
    ("line", "key", "values"),
    [
        (
            "8k at 5 for 5 years, monthly?",
            "loan",
            (("amount", 8000, "8k"), ("rate", 5, "5"), ("years", 5, "5 years")),
        ),
        (
            "a 20k car, financing all 20k at 6% for 5 years",
            "car",
            (
                ("price", 20000, "20k"),
                ("amount", 20000, "20k"),
                ("rate", 6, "6%"),
                ("years", 5, "5 years"),
            ),
        ),
    ],
)
def test_one_number_said_at_two_places_is_two_values(
    line: str, key: str, values: tuple[tuple[str, float, str], ...]
) -> None:
    assert checked_request(_reading(key, *values), Chat(user_lines=[line], replies=[])) is not None


def test_a_goal_reached_says_0_and_a_goal_never_reached_says_why() -> None:
    reached = _reading(
        "goal_time", ("goal", 45000, "45000"), ("start", 50000, "50000"), ("deposit", 100, "100")
    )
    line = "i have 50000 and want 45000, i save 100 a month, how long"
    request = checked_request(reached, Chat(user_lines=[line], replies=[]))
    assert request is not None
    worked = work(request, None)
    assert worked is not None
    block = money_block(request, worked, None)
    assert "reached 0;" in block or "reached 0." in block
    assert "-0" not in block
    never = checked_request(
        _reading("goal_time", ("goal", 1000, "1000"), ("deposit", 0, "0 a month")),
        Chat(user_lines=["i want 1000 and save 0 a month"], replies=[]),
    )
    assert never is not None
    nothing = work(never, None)
    assert nothing is not None
    assert "the deposits never reach the goal" in money_block(never, nothing, None)


def test_compared_deposits_state_the_months_between_them() -> None:
    line = "¿qué es mejor para llegar a 40.000 €, ahorrar 600 o 800 al mes? tengo 8.000 ahorrados"
    reading = _reading(
        "goal_time",
        ("goal", 40000, "40.000 €"),
        ("start", 8000, "8.000 ahorrados"),
        ("deposit", 600, "600"),
        ("deposit", 800, "800 al mes"),
    )
    request = checked_request(reading, Chat(user_lines=[line], replies=[]))
    assert request is not None and request.versus is not None
    first, second = work(request, None), work(request.versus, None)
    assert first is not None and second is not None
    block = money_block(request, first, None, versus=second)
    assert "monthly deposits until the goal is reached 14 less" in block


async def test_a_comparison_turn_is_worked_both_ways_by_the_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.money import service

    async def no_average(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(service, "current_average", no_average)
    request = checked_request(*_compared())
    assert request is not None
    turn = await service._prepared(
        request,
        _COMPARE,
        Settings(_env_file=None),  # type: ignore[call-arg]
        None,
        user=None,
        location=None,
        last_reply="",
    )
    assert "Results with term in years 5: monthly payment 162.21" in turn.block
    assert "monthly payment 88.48 less" in turn.block


# --- Review of #2878, round 2 -------------------------------------------------------------


def test_a_down_payment_compared_is_the_replys() -> None:
    """Two down payments move the amount and the cash at once: no card's totals weigh both."""
    line = "30k car, 10% down or 20% down at 6% for 5 years"
    reading = _reading(
        "car",
        ("price", 30000, "30k"),
        ("down_percent", 10, "10% down"),
        ("down_percent", 20, "20% down"),
        ("rate", 6, "6%"),
        ("years", 5, "5 years"),
    )
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


@pytest.mark.parametrize(
    ("lines", "values"),
    [
        (
            ["loan 8k at 8% for 5 years", "hmm what about 15 years"],
            (
                ("amount", 8000, "8k"),
                ("rate", 8, "8%"),
                ("years", 5, "5 years"),
                ("years", 15, "15 years"),
            ),
        ),
        (
            ["a car for 40k", "The interest is 6", "Down payment is 16 percent"],
            (("price", 40000, "40k"), ("rate", 6, "6"), ("rate", 16, "16 percent")),
        ),
    ],
)
def test_a_quote_inside_a_bigger_number_is_not_in_the_last_line(
    lines: list[str], values: tuple[tuple[str, float, str], ...]
) -> None:
    reading = _reading("car" if values[0][0] == "price" else "loan", *values)
    assert checked_request(reading, Chat(user_lines=lines, replies=[])) is None


@pytest.mark.parametrize(
    "lines",
    [
        ["20k car at 7% for 5 years", "im 50 lol, can i pay it off early?"],
        ["i spend $50 on gas a week", "20k car at 7% for 5 years, can i pay it off early?"],
    ],
)
def test_a_bare_number_or_an_older_line_does_not_make_a_replys_extra_the_users(
    lines: list[str],
) -> None:
    reading = _reading("car", ("price", 20000, "20k"), ("rate", 7, "7%"), ("years", 5, "5 years"))
    extra = _reading("car", ("extra", 50, "50"), by="assistant").values
    request = checked_request(
        reading.model_copy(update={"values": [*reading.values, *extra]}),
        Chat(user_lines=lines, replies=["Paying an extra 50 a month would save interest."]),
    )
    assert request is not None and "extra" not in request.values


@pytest.mark.parametrize(
    "line",
    [
        "the laptop costs 45000 birr, i save 3500 birr a month at 7%, how long until i have enough",
        "need $3,000 for a trip, saving $250 a month at 4%, when will I have it",
    ],
)
def test_a_price_beside_a_deposit_is_never_the_start(line: str) -> None:
    assert read_money_request(line) is None


@pytest.mark.parametrize(
    "line", ["invest 10k plus 500 a month at 7%", "i invest 10k now and 500 a month at 7%"]
)
def test_a_sum_invested_now_is_the_start(line: str) -> None:
    request = read_money_request(line)
    assert request is not None
    assert request.values["start"] == 10000 and request.values["deposit"] == 500


def test_a_price_equal_to_the_loan_is_nothing_down() -> None:
    line = "a 20k car loan at 6% for 5 years"
    reading = _reading(
        "car",
        ("price", 20000, "20k"),
        ("amount", 20000, "20k"),
        ("rate", 6, "6%"),
        ("years", 5, "5 years"),
    )
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is not None


# --- Review of #2878, follow-ups ------------------------------------------------------------


def test_a_goal_never_reached_says_so_on_the_card_in_its_own_words() -> None:
    """A deposit of 0 never reaches the goal: the card says that, never "Never at this
    payment", a debt's words in am, hi and tr."""
    request = checked_request(
        _reading("goal_time", ("goal", 1000, "1000"), ("deposit", 0, "0 a month")),
        Chat(user_lines=["i want 1000 and save 0 a month"], replies=[]),
    )
    card = checked_request(
        _reading("card", ("balance", 5000, "5000"), ("apr", 22, "22% apr"), ("payment", 50, "50")),
        Chat(user_lines=["5000 on my card at 22% apr paying 50 a month"], replies=[]),
    )
    assert request is not None and card is not None
    goal, payoff = work(request, None), work(card, None)
    assert goal is not None and payoff is not None
    assert goal.outputs["months"] is None and payoff.outputs["months"] is None
    goal_card = calculator_fence(goal, None, "")
    payoff_card = calculator_fence(payoff, None, "")
    assert goal_card is not None and payoff_card is not None
    assert '"never_key":"money.never_goal"' in goal_card
    assert '"never_key":"money.never"' in payoff_card and "never_goal" not in payoff_card


@pytest.mark.parametrize(
    ("line", "values"),
    [
        (
            "30k car, 5k down or 20% down at 6% for 5 years",
            (("down", 5000, "5k down"), ("down_percent", 20, "20% down")),
        ),
        (
            "5000 on my card, 22% apr or 18% interest if i move it, paying 200 a month",
            (("apr", 22, "22% apr"), ("rate", 18, "18% interest")),
        ),
    ],
)
def test_two_slots_for_one_value_that_disagree_are_no_request(
    line: str, values: tuple[tuple[str, float, str], ...]
) -> None:
    """A sum down and a share down apart ("5k down or 20% down") were worked as the sum alone:
    the other option dropped, unsaid."""
    if values[0][0] == "down":
        reading = _reading(
            "car", ("price", 30000, "30k"), *values, ("rate", 6, "6%"), ("years", 5, "5 years")
        )
    else:
        reading = _reading("card", ("balance", 5000, "5000"), *values, ("payment", 200, "200"))
    assert checked_request(reading, Chat(user_lines=[line], replies=[])) is None


@pytest.mark.parametrize(
    ("line", "price", "share", "amount"),
    [
        ("25k car, 5k down so 20% down, at 6% for 5 years", 25000, 20, 20000),
        # A share rounded to a whole percent: 5,000 of 32,000 is 15.6% (review of #2888).
        ("32k car, 5k down which is about 15%, at 6% for 5 years", 32000, 15, 27000),
    ],
)
def test_a_sum_down_and_its_share_said_alike_stand(
    line: str, price: float, share: float, amount: float
) -> None:
    reading = _reading(
        "car",
        ("price", price, line.split()[0]),
        ("down", 5000, "5k down"),
        ("down_percent", share, f"{share}%"),
        ("rate", 6, "6%"),
        ("years", 5, "5 years"),
    )
    request = checked_request(reading, Chat(user_lines=[line], replies=[]))
    assert request is not None and request.values["amount"] == amount


def test_a_card_s_apr_and_rate_said_roughly_alike_stand() -> None:
    line = "5000 on my card at 24.99% apr, about 25% interest, paying 200 a month"
    reading = _reading(
        "card",
        ("balance", 5000, "5000"),
        ("apr", 24.99, "24.99% apr"),
        ("rate", 25, "25% interest"),
        ("payment", 200, "200"),
    )
    request = checked_request(reading, Chat(user_lines=[line], replies=[]))
    assert request is not None and request.values["apr"] == 24.99


def _block_compared(reading: MoneyReading, line: str) -> str:
    request = checked_request(reading, Chat(user_lines=[line], replies=[]))
    assert request is not None and request.versus is not None
    first, second = work(request, None), work(request.versus, None)
    assert first is not None and second is not None
    return money_block(request, first, None, versus=second)


def test_the_sliders_reach_the_other_option_only_when_they_do() -> None:
    """A 5k loan's amount slider runs 1,000-20,000: a 100k loan is on no slider of its card."""
    far = _block_compared(
        _reading(
            "loan",
            ("amount", 5000, "5k"),
            ("amount", 100000, "100k"),
            ("rate", 6, "6%"),
            ("years", 5, "5 years"),
        ),
        "compare a 5k loan vs a 100k loan at 6% for 5 years",
    )
    assert "sliders reach" not in far
    near = _block_compared(*_compared()[:1], _COMPARE)
    assert "Its sliders reach the other." in near


def test_a_gap_in_months_is_the_gap_between_the_months_shown() -> None:
    """33.7 and 20.1 months are 13.6 apart, not 13.6763."""
    block = _block_compared(
        _reading(
            "card",
            ("balance", 5000, "5000"),
            ("apr", 22, "22% apr"),
            ("payment", 200, "200"),
            ("payment", 300, "300"),
        ),
        "5000 on my card at 22% apr, paying 200 or 300 a month",
    )
    assert "33.7" in block and "20.1" in block
    assert re.search(r"months to pay off 13\.6 less", block), block
    assert "13.67" not in block


def test_the_extra_s_last_payment_is_never_said_to_be_smaller_than_it_is() -> None:
    """6,000 at 0% with 50 extra ends on a full 150: "the last one smaller" contradicted it."""
    request = checked_request(
        _reading(
            "loan",
            ("amount", 6000, "6000"),
            ("rate", 0, "0%"),
            ("months", 60, "60 months"),
            ("extra", 50, "extra 50"),
        ),
        Chat(user_lines=["6000 loan at 0% for 60 months, i pay an extra 50"], replies=[]),
    )
    assert request is not None and request.product.key == "extra"
    worked = work(request, None)
    assert worked is not None
    block = money_block(request, worked, None)
    assert "the last one smaller" not in block
    assert "the last one may be smaller 40" in block
    assert "the last payment 150.00" in block


def test_months_that_show_alike_state_no_gap() -> None:
    """19.99 and 19.95 months both show as 20: no "0 more" (review of #2888)."""
    block = _block_compared(
        _reading(
            "card",
            ("balance", 5000, "5000"),
            ("apr", 22, "22% apr"),
            ("payment", 301, "301"),
            ("payment", 301.5, "301.5"),
        ),
        "5000 on my card at 22% apr, paying 301 or 301.5 a month",
    )
    assert "months to pay off 20;" in block or "months to pay off 20." in block, block
    assert "months to pay off 0" not in block
