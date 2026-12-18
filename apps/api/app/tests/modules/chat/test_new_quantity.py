# ruff: noqa: RUF002, RUF003 -- replies write × and −.
"""A step into another quantity is never a slip: a unit's factor or a number the question
states (physics round, 2026-12-17: 10.05 L/s "corrected" to 0.0101 L/s, a month's 300 kWh to
the day's 10 kWh). A correction stands only on the server's own arithmetic of the same
quantity in the same unit."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.chain_cards import held_to_chains
from app.modules.chat.worked.new_quantity import converts, scaled_by_the_question
from app.modules.chat.worked.question_values import question_numbers
from app.modules.chat.worked.working_check import working_note


def _card(value: str) -> str:
    return f"\n\n**Answer**\n\n```answer\nverified: false\n{value}\n```"


def _card_of(text: str) -> str:
    return text.split("```answer\nverified: false\n", 1)[1].split("\n```", 1)[0]


# The live turn (T15 #11): m³/s worked into L/s on the same name.
_FLOW = (
    "**Substitution**  \n"
    "$Q = 5.02655 \\times 10^{-3} \\times 2$  \n"
    "$Q = 1.00531 \\times 10^{-2}\\,\\text{m}^3/\\text{s}$  \n"
    "$Q = 1.00531 \\times 10^{-2} \\times 1000$  \n"
    "$Q = 10.0531\\,\\text{L/s}$" + _card("10.05\\ \\mathrm{L/s}")
)
_FLOW_Q = (
    "water flows through a pipe of radius 4 cm at 2 m/s, then into a 2 cm radius pipe. "
    "speed there? flow rate in L/s?"
)
# The live turn (T11 #4): a day's energy carded as the month's.
_HEATER = (
    "**Given**  \n$P = 2\\,\\mathrm{kW}$  \n$t = 5\\,\\mathrm{h}$  \n$n = 30\\,\\mathrm{days}$\n\n"
    "**Formula**  \n$E = P \\times t$\n\n"
    "**Substitution**  \n$E = 2 \\times 5$  \n$E = 10\\,\\mathrm{kWh}$"
    + _card("300\\,\\mathrm{kWh}")
    + "\n\nThe heater uses $10$ kWh each day, so over $30$ days the total is "
    "$10 \\times 30 = 300$ kWh."
)
_HEATER_Q = "a 2 kW heater runs 5 hours a day for 30 days. cost at 15 cents per kWh?"


def _converted(name: str, method: str, first: str, step: str, then: str, card: str) -> str:
    return (
        f"**Substitution**  \n${name} = {method}$  \n${name} = {first}$  \n"
        f"${name} = {step}$  \n${name} = {then}$" + _card(card)
    )


# Each a step into another unit on the same name, the unit before it unread.
_CONVERSIONS = [
    # m³/s to L/s
    _converted(
        "Q",
        "2.5 \\times 10^{-3} \\times 4",
        "1.0 \\times 10^{-2}\\,\\text{m}^3/\\text{s}",
        "1.0 \\times 10^{-2} \\times 1000",
        "10\\,\\text{L/s}",
        "10\\,\\mathrm{L/s}",
    ),
    # per second to per minute
    _converted(
        "Q",
        "2.5 \\times 10^{-3} \\times 4",
        "1.0 \\times 10^{-2}\\,\\text{m}^3/\\text{s}",
        "1.0 \\times 10^{-2} \\times 60",
        "0.6\\,\\text{m}^3/\\text{min}",
        "0.6\\,\\mathrm{m^3/min}",
    ),
    # m/s to km/h
    _converted(
        "v",
        "12.5 \\times 2",
        "25\\,\\text{m}/\\text{s}",
        "25 \\times 3.6",
        "90\\,\\text{km/h}",
        "90\\,\\mathrm{km/h}",
    ),
    # kg/m³ to g/cm³
    _converted(
        "\\rho",
        "2400 / 2",
        "1200\\,\\text{kg}/\\text{m}^3",
        "1200 / 1000",
        "1.2\\,\\text{g/cm}^3",
        "1.2\\,\\mathrm{g/cm^3}",
    ),
    # J/s to kW
    _converted(
        "P",
        "1.5 \\times 10^{3} \\times 2",
        "3.0 \\times 10^{3}\\,\\text{J}/\\text{s}",
        "3.0 \\times 10^{3} / 1000",
        "3\\,\\text{kW}",
        "3\\,\\mathrm{kW}",
    ),
    # m/s² to cm/s²
    _converted(
        "a",
        "12 / 4",
        "3\\,\\text{m}/\\text{s}^2",
        "3 \\times 100",
        "300\\,\\text{cm/s}^2",
        "300\\,\\mathrm{cm/s^2}",
    ),
    # m³/s to L/min, two factors
    _converted(
        "Q",
        "4 \\times 10^{-4} \\times 5",
        "2 \\times 10^{-3}\\,\\text{m}^3/\\text{s}",
        "2 \\times 10^{-3} \\times 1000 \\times 60",
        "120\\,\\text{L/min}",
        "120\\,\\mathrm{L/min}",
    ),
    # J to kWh
    _converted(
        "E",
        "3.6 \\times 10^{6} \\times 2",
        "7.2 \\times 10^{6}\\,\\text{J}",
        "7.2 \\times 10^{6} / 3600000",
        "2\\,\\text{kWh}",
        "2\\,\\mathrm{kWh}",
    ),
    # m s⁻¹ to km/h
    _converted(
        "v",
        "5 \\times 10^{2} / 20",
        "25\\,\\text{m}\\,\\text{s}^{-1}",
        "25 \\times 3.6",
        "90\\,\\text{km/h}",
        "90\\,\\mathrm{km/h}",
    ),
    # s to min
    _converted(
        "t",
        "1.8 \\times 10^{3} \\times 3",
        "5.4 \\times 10^{3}\\,\\text{s}",
        "5.4 \\times 10^{3} / 60",
        "90\\,\\text{min}",
        "90\\,\\mathrm{min}",
    ),
]


@pytest.mark.parametrize("reply", [_FLOW, *_CONVERSIONS])
def test_a_unit_conversion_on_the_same_name_is_no_slip(reply: str) -> None:
    text, notes = held_to_chains(reply, _FLOW_Q if reply is _FLOW else "")
    assert _card_of(text) == _card_of(reply)
    assert notes.corrected is None and notes.slip is None
    assert not notes.changed


# Each card the chain's value times or over a number the question states.
_COUNTS = [
    (_HEATER, _HEATER_Q),
    (
        "**Substitution**  \n$W = 50 \\times 3$  \n$W = 150\\,\\mathrm{L}$"
        + _card("1050\\,\\mathrm{L}"),
        "A family uses 50 L per shower, 3 showers a day. How much water in 7 days?",
    ),
    (
        "**Substitution**  \n$L = 2 \\times 6$  \n$L = 12\\,\\mathrm{m}$"
        + _card("3\\,\\mathrm{m}"),
        "A rope made of 2 lengths of 6 m is cut into 4 equal pieces. How long is each piece?",
    ),
    (
        "**Substitution**  \n$E = 60 \\times 5$  \n$E = 300\\,\\mathrm{Wh}$"
        + _card("2100\\,\\mathrm{Wh}"),
        "A 60 W bulb is on 5 hours a day. How much energy does it use in 7 days?",
    ),
]


@pytest.mark.parametrize(("reply", "question"), _COUNTS)
def test_a_card_scaled_by_a_stated_count_is_another_quantity(reply: str, question: str) -> None:
    text, notes = held_to_chains(reply, question)
    assert _card_of(text) == _card_of(reply)
    assert notes.corrected is None


@pytest.mark.parametrize(
    ("reply", "question"),
    [
        (
            "**Substitution**  \n$E = 2 \\times 5$  \n$E = 10\\,\\mathrm{kWh}$  \n"
            "$E = 10 \\times 30$  \n$E = 300\\,\\mathrm{kWh}$" + _card("300\\,\\mathrm{kWh}"),
            _HEATER_Q,
        ),
        (
            "**Substitution**  \n$V = 50 \\times 3$  \n$V = 150$  \n$V = 150 \\times 7$  \n"
            "$V = 1050\\,\\mathrm{L}$" + _card("1050\\,\\mathrm{L}"),
            "A family uses 50 L per shower, 3 showers a day. How much water in 7 days?",
        ),
    ],
)
def test_a_step_times_a_stated_count_on_the_same_name_is_no_slip(reply: str, question: str) -> None:
    text, notes = held_to_chains(reply, question)
    assert _card_of(text) == _card_of(reply)
    assert notes.corrected is None and notes.slip is None
    assert working_note(reply, question) is None


def test_a_real_slip_is_still_corrected() -> None:
    """2.0 / (400 × 1.0 × 10⁻⁴) is 50, not 50000: arithmetic the server redoes (u8-28)."""
    reply = (
        "**Substitution**  \n"
        "$H = \\frac{100 - 30}{\\frac{2.0}{400 \\times 1.0 \\times 10^{-4}} + "
        "\\frac{1.2}{50 \\times 1.0 \\times 10^{-4}}}$  \n"
        "$H = \\frac{70}{50000 + 240000}$  \n"
        "$H = 2.4138 \\times 10^{-4}\\,\\mathrm{W}$" + _card("2.41 \\times 10^{-4}\\,\\mathrm{W}")
    )
    text, notes = held_to_chains(reply, "")
    assert _card_of(text) == "0.24\\,\\mathrm{W}"
    assert notes.corrected is not None and "slips at" in notes.corrected


@pytest.mark.parametrize(
    ("value", "before", "plain", "question", "expected"),
    [
        (10.0531, 0.0100531, "1.00531e-2*1000", "", True),
        (36.0, 10.0, "10*3.6", "", True),
        (1.25, 75.0, "75/60", "", True),
        (300.0, 10.0, "10*30", "for 30 days", True),
        (300.0, 10.0, "10*30", "", False),  # 30 is no unit's factor and not stated
        (12.0, 10.0, "10*1.2", "", False),
        (10.0, 10.0, "10*1000", "", False),
    ],
)
def test_converts(value: float, before: float, plain: str, question: str, expected: bool) -> None:
    assert converts(value, before, plain, question_numbers(question)) is expected


def test_scaled_by_the_question() -> None:
    keys = question_numbers("for 30 days")
    assert scaled_by_the_question(300.0, 10.0, keys)
    assert scaled_by_the_question(1 / 3, 10.0, keys)
    assert not scaled_by_the_question(310.0, 10.0, keys)


@pytest.mark.parametrize(
    ("reply", "question"),
    [
        (
            "**Substitution**  \n$E = 2 \\times 5$  \n$E = 2 \\times 5 \\times 30$  \n"
            "$E = 300\\,\\mathrm{kWh}$",
            "a 2 kW heater runs 5 hours a day for 30 days",
        ),
        (
            "**Substitution**  \n$Q = 5 \\times 2 \\times 10^{-3}$  \n"
            "$Q = 5 \\times 2 \\times 10^{-3} \\times 1000$  \n$Q = 10\\,\\text{L/s}$",
            "",
        ),
        (
            "**Substitution**  \n$W = 50 \\times 3$  \n$W = 50 \\times 3 \\times 7$  \n"
            "$W = 1050\\,\\mathrm{L}$",
            "50 L per shower, 3 showers a day, for 7 days",
        ),
    ],
)
def test_a_line_working_the_same_name_into_another_quantity_takes_no_step_note(
    reply: str, question: str
) -> None:
    assert working_note(reply, question) is None


def test_a_line_that_breaks_its_value_still_takes_the_step_note() -> None:
    reply = "**Substitution**  \n$E = 2 \\times 5$  \n$E = 2 + 9$  \n$E = 11\\,\\mathrm{kWh}$"
    assert working_note(reply, "a heater runs 5 hours a day") is not None
