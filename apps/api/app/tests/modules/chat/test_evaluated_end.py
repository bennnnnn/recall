"""A working that stops on a sum gets the row that reaches its card (``evaluated_end``)."""

from __future__ import annotations

import pytest

from app.modules.chat.evaluated_end import evaluated_ends
from app.modules.chat.rounded_end import rounded_ends


def _reply(line: str, card: str) -> str:
    return (
        f"**Substitution**  \n${line}$\n\n**Answer**\n\n```answer\nverified: false\n{card}\n```\n"
    )


@pytest.mark.parametrize(
    ("line", "card", "row"),
    [
        # Physics w03 (2026-12-02): the root left unworked over its card.
        (r"v_a = \sqrt{784}", r"v_a = 28\,\mathrm{m/s}", r"$v_a = 28\,\mathrm{m/s}$"),
        # Maths t05: the sine rule's value, then the card's rounding.
        (
            r"b = \frac{10 \sin 60^\circ}{\sin 40^\circ}",
            r"\approx 13.47",
            r"$b = 13.47296 \approx 13.47$",
        ),
        (
            r"v_b = \sqrt{294}",
            r"v_b = 17.15\,\mathrm{m/s}",
            r"$v_b = 17.14643\,\mathrm{m/s} \approx 17.15\,\mathrm{m/s}$",
        ),
    ],
)
def test_evaluated_end_adds_the_row_that_reaches_the_card(line: str, card: str, row: str) -> None:
    out = rounded_ends(evaluated_ends(_reply(line, card)))
    assert f"${line}$  \n{row}\n\n**Answer**" in out


def test_evaluated_end_follows_each_named_value_of_a_card() -> None:
    # Maths c01: the midpoint's two coordinates, each left as a fraction.
    text = (
        "$x_m = \\frac{2}{2}$  \n$y_m = \\frac{-2}{2}$\n\n**Answer (b)**\n\n```answer\n"
        "verified: false\nx_m = 1\\,\\mathrm{units},\\quad y_m = -1\\,\\mathrm{units}\n```\n"
    )
    out = evaluated_ends(text)
    assert "$x_m = \\frac{2}{2}$  \n$x_m = 1\\,\\mathrm{units}$  \n$y_m" in out
    assert "$y_m = \\frac{-2}{2}$  \n$y_m = -1\\,\\mathrm{units}$\n\n" in out


@pytest.mark.parametrize(
    ("line", "card"),
    [
        (r"v = \sqrt{900}", r"v = 28\,\mathrm{m/s}"),  # another value: not this pass's
        (r"v = 28", r"v = 28\,\mathrm{m/s}"),  # already a number
        (r"F = ma", r"F = 20\,\mathrm{N}"),  # letters
        (r"x = \frac{1}{3}", r"\frac{1}{3}"),  # an exact card
    ],
)
def test_evaluated_end_leaves_other_lines(line: str, card: str) -> None:
    text = _reply(line, card)
    assert evaluated_ends(text) == text


def test_evaluated_end_keeps_a_maths_exact_form_as_the_last_line() -> None:
    text = _reply(r"c = \sqrt{34}", r"c \approx 5.83")
    assert evaluated_ends(text, exact_forms_end=True) == text
    whole = _reply(r"c = \sqrt{784}", r"c = 28")
    assert "$c = 28$" in evaluated_ends(whole, exact_forms_end=True)


def test_evaluated_end_needs_the_line_to_be_maths_alone() -> None:
    text = (
        "The speed is $v = \\sqrt{784}$ at the bottom.\n\n**Answer**\n\n```answer\n"
        "verified: false\nv = 28\\,\\mathrm{m/s}\n```\n"
    )
    assert evaluated_ends(text) == text


def test_evaluated_end_leaves_a_power_of_ten_and_a_line_that_goes_on() -> None:
    # A value in powers of ten is no sum (chemistry ca13-t07); "$= 1$" already works it out.
    power = _reply(r"K_{p} = 1.2 \times 10^{-4}", r"K_p = 1.2 \times 10^{-4}")
    assert evaluated_ends(power) == power
    goes_on = (
        "$y = 7 - 2 \\left(3\\right)$  \n$= 1$\n\n**Answer**\n\n```answer\nverified: false\n"
        "x = 3,\\quad y = 1\n```\n"
    )
    assert evaluated_ends(goes_on) == goes_on


@pytest.mark.parametrize(
    ("line", "card"),
    [
        # Review of #2720: a card that is more than a name, a number and a unit.
        (r"A = \pi (2.5)^2", r"A = 6.25\pi \approx 19.63\,\mathrm{cm^2}"),
        (r"m = 1000 \times 1.5", r"m = 1{,}500\,\mathrm{kg}"),
        # 3.5 is no rounding of a whole card the rule left (rounding_of).
        (r"x = \frac{7}{2}", r"x = 3"),
    ],
)
def test_evaluated_end_adds_no_row_a_card_does_not_hold(line: str, card: str) -> None:
    text = _reply(line, card)
    assert evaluated_ends(text) == text


def test_evaluated_end_skips_a_line_with_no_equals_and_one_rounded_below() -> None:
    bare = "**Required**  \n$b$\n\n**Answer**\n\n```answer\nverified: false\n\\approx 13.47\n```\n"
    assert evaluated_ends(bare) == bare
    rounded = (
        "$b = \\frac{10 \\sin 60^\\circ}{\\sin 40^\\circ}$  \n$b \\approx 13.47$\n\n"
        "**Answer**\n\n```answer\nverified: false\n\\approx 13.47\n```\n"
    )
    assert evaluated_ends(rounded) == rounded


def test_the_pass_reads_the_turns_subject_for_maths_exact_forms() -> None:
    from types import SimpleNamespace
    from typing import cast

    from app.modules.chat.evaluated_end import end_on_values
    from app.modules.chat.finalize.finalize_passes import FinalizeState

    text = _reply(r"v = \sqrt{784}", r"v = 28")
    state = SimpleNamespace(text=text, ctx=SimpleNamespace(live_read=None))
    assert "$v = 28$" in end_on_values(cast(FinalizeState, state)).split("**Answer**")[0]


def test_a_rounded_value_is_written_only_where_rounded_end_ends_it() -> None:
    # Review 2 of #2720: a card of several values is never rounded by ``rounded_end``.
    text = (
        "$v_b = \\sqrt{294}$\n\n**Answer**\n\n```answer\nverified: false\n"
        "v_a = 28\\,\\mathrm{m/s},\\quad v_b = 17.15\\,\\mathrm{m/s}\n```\n"
    )
    assert evaluated_ends(text) == text


def test_a_display_line_that_works_it_out_counts() -> None:
    text = (
        "$v = \\sqrt{784}$\n\n$$v = 28\\,\\mathrm{m/s}$$\n\n**Answer**\n\n```answer\n"
        "verified: false\nv = 28\\,\\mathrm{m/s}\n```\n"
    )
    assert evaluated_ends(text) == text


@pytest.mark.parametrize(
    "line",
    [r"\det(A) = 18 - 12", r"f(4) = 2 + 4", r"= \frac{36}{6}", r"\frac{3!}{1!} = \frac{6}{1}"],
)
def test_a_calculation_can_end_without_a_simple_variable(line: str) -> None:
    reply = _reply(line, "6")
    finished = evaluated_ends(reply, exact_forms_end=True)
    assert f"${line}$  \n$= 6$\n\n**Answer**" in finished
    assert evaluated_ends(finished, exact_forms_end=True) == finished
    assert evaluated_ends(_reply(line, "7"), exact_forms_end=True) == _reply(line, "7")
    assert evaluated_ends(_reply(line, "x = 6"), exact_forms_end=True) == _reply(line, "x = 6")


def test_factorial_working_can_finish_but_inequalities_cannot() -> None:
    line = r"\frac{6!}{4!} = \frac{720}{24}"
    text = evaluated_ends(_reply(line, "30"), exact_forms_end=True)
    assert "$= 30$" in text
    different = _reply(r"f(x) != \frac{720}{24}", "30")
    assert evaluated_ends(different, exact_forms_end=True) == different
