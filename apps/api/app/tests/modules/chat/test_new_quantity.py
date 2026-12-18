# ruff: noqa: RUF002, RUF003 -- replies write × and −.
"""A step into another quantity is never a slip: a unit's factor or a number the question
states (physics round, 2026-12-17: 10.05 L/s "corrected" to 0.0101 L/s, a month's 300 kWh to
the day's 10 kWh). A correction stands only on the server's own arithmetic of the same
quantity in the same unit."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.chain_cards import held_to_chains
from app.modules.chat.worked.new_quantity import Steps, counted_numbers
from app.modules.chat.worked.working_check import working_note, wrong_steps
from app.modules.chat.worked.working_pass import checked_working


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


def _units(name: str, before: str, after: str) -> tuple[str, int]:
    """A reply writing ``name`` in ``before``, then a step, then in ``after``; the step's place."""
    head = f"${name} = 1\\,\\text{{{before}}}$  \n" if before else ""
    reply = f"{head}${name} = STEP$  \n${name} = 1\\,\\text{{{after}}}$"
    return reply, reply.index("STEP")


@pytest.mark.parametrize(
    ("value", "before", "plain", "question", "units", "expected"),
    [
        (10.0531, 0.0100531, "1.00531e-2*1000", "", ("m^3/s", "L/s"), True),
        (36.0, 10.0, "10*3.6", "", ("m/s", "km/h"), True),
        (1.25, 75.0, "75/60", "", ("min", "h"), True),
        (300.0, 10.0, "10*30", "for 30 days", None, True),
        (300.0, 10.0, "10*30", "", ("m", "km"), False),  # 30 is no unit's factor, not stated
        (12.0, 10.0, "10*1.2", "", ("m", "km"), False),
        # A power of ten where the working writes the name in one unit: a slip.
        (10.0531, 0.0100531, "1.00531e-2*1000", "", None, False),
        (10.0531, 0.0100531, "1.00531e-2*1000", "", ("W", "W"), False),
        # The wrong way round: m/s to km/h is × 3.6, never ÷ 3.6 (review of #3119).
        (6.944, 25.0, "25/3.6", "", ("m/s", "km/h"), False),
        # A rounded value carried, within the rounding the step writes.
        (10.1, 0.0100531, "(1.01e-2)*1000", "", ("m^3/s", "L/s"), True),
        # A sum is no product: "10 + 90" carries no 10.
        (100.0, 10.0, "10+90", "", ("A", "mA"), False),
        # A factor the chain worked with, or g, is no count.
        (2940.0, 294.0, "98*3*10", "a 10 kg box is lifted 3 m", None, False),
        (16.0, 8.0, "8*2", "a 2 kg cart at 4 m/s^2", None, False),
        (98.0, 10.0, "10*9.8", "take g = 9.8 for 3 days", None, False),
        # A power is one factor: the 3 of 10^3 is no count.
        (3000.0, 1.0, "1*10**3", "3 days", None, False),
    ],
)
def test_converts(
    value: float,
    before: float,
    plain: str,
    question: str,
    units: tuple[str, str] | None,
    expected: bool,
) -> None:
    reply, at = _units("Q", *units) if units else ("", 0)
    steps = Steps.of(question, reply)
    assert steps.converts(value, before, plain, name="Q", at=at, used="") is expected


def test_a_count_the_working_used_is_never_new() -> None:
    """Review of #3119: "a = 20/4", then "a = 5 × 4": the 4 seconds again is a slip."""
    steps = Steps.of("A car speeds up by 20 m/s in 4 seconds. Acceleration?", "")
    assert not steps.converts(20.0, 5.0, "5*4", name="a", at=0, used="\\frac{20}{4}")
    assert steps.converts(20.0, 5.0, "5*4", name="a", at=0, used="10/2")


def test_only_counts_and_durations_are_counted() -> None:
    counts = counted_numbers(
        "A 2 kW heater runs 5 hours a day for 30 days; 4 people share it. A 10 kg box, 4 kg "
        "boxes, g = 9.8, 3 m/s^2, 10^3 Pa, Q3."
    )
    assert counts == {"5.0", "30.0", "4.0"}
    # Masses, weights and powers are no counts; nor the 500 of "1,500 days" (review of #3119).
    for words in ("2 tonnes", "150 pounds", "70 kilos", "5 lbs", "1500 kilowatts", "1,500 days"):
        assert counted_numbers(f"A {words} thing.") == frozenset(), words


def test_scaled_by_the_question() -> None:
    steps = Steps.of("for 30 days", "")
    assert steps.scaled(300.0, 10.0, "2*5")
    assert steps.scaled(1 / 3, 10.0, "2*5")
    assert not steps.scaled(310.0, 10.0, "2*5")
    # A count the working already used is no new quantity.
    assert not steps.scaled(300.0, 10.0, "300/30")
    # g, a mass or a power is never a count: a card ten times its chain is a slip.
    assert not Steps.of("take g = 10, a 10 kg mass", "").scaled(25.0, 2.5, "50/20")
    # A card that copies a given is no total of it.
    assert not Steps.of("20 m/s in 4 seconds", "").scaled(20.0, 5.0, "10/2")


@pytest.mark.parametrize(
    ("reply", "question"),
    [
        (
            "**Substitution**  \n$E = 2 \\times 5$  \n$E = 2 \\times 5 \\times 30$  \n"
            "$E = 300\\,\\mathrm{kWh}$",
            "a 2 kW heater runs 5 hours a day for 30 days",
        ),
        (
            "**Substitution**  \n$Q = 5 \\times 2 \\times 10^{-3}\\,\\text{m}^3/\\text{s}$  \n"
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


@pytest.mark.parametrize(
    ("reply", "question"),
    [
        # A factor the chain already worked with: the 10 kg moved, 294 J became 2940 J.
        (
            "**Substitution**  \n$W = 10 \\times 9.8 \\times 3$  \n$W = 98 \\times 3 \\times 10$"
            "  \n$W = 2940\\,\\mathrm{J}$",
            "A 10 kg box is lifted 3 m. Work done?",
        ),
        (
            "**Substitution**  \n$F = 2 \\times 4$  \n$F = 8 \\times 2$  \n$F = 16\\,\\mathrm{N}$",
            "A 2 kg cart accelerates at 4 m/s^2. Net force?",
        ),
        # A denominator lost: "10 + 90" carries no 10 to multiply.
        (
            "**Substitution**  \n$I = \\frac{10 + 90}{10}$  \n$I = 10 + 90$  \n"
            "$I = 100\\,\\mathrm{A}$",
            "",
        ),
        # A power of ten with no unit change written: a slip.
        (
            "**Substitution**  \n$P = 4 \\times 5\\,\\mathrm{W}$  \n$P = 4 \\times 5 \\times 10$"
            "  \n$P = 200\\,\\mathrm{W}$",
            "",
        ),
        # Review of #3119, round 2. A unit changed later on the name changes nothing here.
        (
            "**Substitution**  \n$W = 10 \\times 9.8 \\times 3$  \n$W = 98 \\times 3 \\times 10$"
            "  \n$W = 2940\\,\\mathrm{J}$  \n$W = 2.94\\,\\mathrm{kJ}$",
            "A 10 kg box is lifted 3 m. Work done?",
        ),
        (
            "**Substitution**  \n$P = 4 \\times 5\\,\\mathrm{W}$  \n$P = 4 \\times 5 \\times 10$"
            "  \n$P = 200\\,\\mathrm{W}$  \n$P = 0.2\\,\\mathrm{kW}$",
            "",
        ),
        # A unit's factor the wrong way round.
        (
            "**Substitution**  \n$v = 12.5 \\times 2\\,\\mathrm{m/s}$  \n$v = 25 / 3.6$  \n"
            "$v = 6.94\\,\\mathrm{km/h}$",
            "",
        ),
        # A count the working already used, times again.
        (
            "**Substitution**  \n$a = \\frac{20}{4}$  \n$a = 5 \\times 4$  \n"
            "$a = 20\\,\\mathrm{m/s^2}$",
            "A car speeds up by 20 m/s in 4 seconds. Acceleration?",
        ),
        (
            "**Substitution**  \n$x = \\frac{120}{4}$  \n$x = 30 \\times 4$  \n$x = 120$",
            "4 friends share a bill of 120 dollars. How much does each pay?",
        ),
    ],
)
def test_a_real_slip_still_takes_the_step_note(reply: str, question: str) -> None:
    """Through the pass finalize runs: each was corrected or named on main, and the first
    version of the conversion rule let them stand."""
    card = reply.rsplit("= ", 1)[1].rstrip("$")  # the last line's value, as it is carded
    text = checked_working(
        reply + _card(card), question, school=True, laid_out=True, decimal_comma=False
    )
    assert "Corrected" in text or "Check this step" in text


def test_a_card_ten_times_its_chain_by_g_is_still_corrected() -> None:
    reply = "**Substitution**  \n$h = \\frac{50}{2 \\times 10}$  \n$h = 2.5\\,\\mathrm{m}$" + _card(
        "25\\,\\mathrm{m}"
    )
    text, notes = held_to_chains(reply, "A ball is thrown up at 10 m/s; take g = 10. Height?")
    assert _card_of(text) == "2.50\\,\\mathrm{m}"
    assert notes.changed


def test_a_rounded_conversion_is_no_slip() -> None:
    reply = (
        "**Substitution**  \n$Q = 1.0053 \\times 10^{-2}\\,\\text{m}^3/\\text{s}$  \n"
        "$Q = 1.01 \\times 10^{-2} \\times 1000$  \n$Q = 10.1\\,\\text{L/s}$"
        + _card("10.1\\,\\mathrm{L/s}")
    )
    text, notes = held_to_chains(reply, "")
    assert _card_of(text) == "10.1\\,\\mathrm{L/s}"
    assert notes.corrected is None


@pytest.mark.parametrize(("reply", "question"), [*_COUNTS, (_FLOW, _FLOW_Q)])
def test_the_live_finalize_pass_keeps_another_quantity(reply: str, question: str) -> None:
    """Through the pass finalize runs (``working_pass.checked_working``): the last-step rule
    (``held_cards``) keeps the card too, and the prose saying it."""
    text = checked_working(reply, question, school=True, laid_out=True, decimal_comma=False)
    assert _card_of(text) == _card_of(reply)
    assert "Corrected" not in text and "Check this step" not in text


def test_the_same_step_on_one_line_is_no_slip() -> None:
    reply = "**Substitution**  \n$E = 2 \\times 5 = 10 \\times 30$  \n$E = 300\\,\\mathrm{kWh}$"
    assert wrong_steps(reply, _HEATER_Q) == []


@pytest.mark.parametrize(
    ("reply", "question", "wrong"),
    [
        # A card that copies a given is corrected (review of #3119, round 2).
        (
            "**Substitution**  \n$a = \\frac{20}{4}$  \n$a = 5\\,\\mathrm{m/s^2}$"
            + _card("20\\,\\mathrm{m/s^2}"),
            "A car speeds up by 20 m/s in 4 seconds. Acceleration?",
            "20",
        ),
        (
            "**Substitution**  \n$v = \\frac{25}{10}$  \n$v = 2.5\\,\\mathrm{m/s}$"
            + _card("25\\,\\mathrm{m/s}"),
            "A cyclist covers 25 m in 10 seconds. Speed?",
            "25",
        ),
        # A mass is no count.
        (
            "**Substitution**  \n$F = 2000 \\times 3$  \n$F = 6000\\,\\mathrm{N}$"
            + _card("12000\\,\\mathrm{N}"),
            "A 2 tonnes car accelerates at 3 m/s^2. Net force?",
            "12000",
        ),
    ],
)
def test_a_card_that_is_no_total_is_still_corrected(reply: str, question: str, wrong: str) -> None:
    text = checked_working(reply, question, school=True, laid_out=True, decimal_comma=False)
    assert not _card_of(text).startswith(wrong)
