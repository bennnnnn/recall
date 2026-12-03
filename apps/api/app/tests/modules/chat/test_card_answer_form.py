"""The form a question asks its answer in, shown at the card; a statistics card by the rule."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.card_intervals import as_interval, interval_cards
from app.modules.chat.worked.card_numbers import card_numbers
from app.services.stem.question_form import asks_interval, asks_power_form
from app.services.stem.rounding_rule import RULE, asked_precision, number_latex


def _card(value: str, check: str = "verified: false") -> str:
    return f"**Answer**\n\n```answer\n{check}\n{value}\n```\n"


def _value(text: str) -> str:
    return text.split("\n")[4]


@pytest.mark.parametrize(
    ("question", "power", "interval"),
    [
        ("Calculate (3.2 x 10^5)(4 x 10^-2) and write the answer in scientific notation.", 1, 0),
        ("Give the distance in standard index form.", 1, 0),
        ("Convert 0.00052 to scientific notation.", 1, 0),
        ("Write 4500 in exponential notation", 1, 0),
        ("Solve 5 - 2x > 11 and write the solution in interval notation.", 0, 1),
        # "Standard form" alone names ax + by = c in the US.
        ("Write the line in standard form.", 0, 0),
        ("What is scientific notation?", 0, 0),
        ("Convert 3.2 x 10^4 from scientific notation to an ordinary number.", 0, 0),
        ("Express the answer to 2 decimal places as interval notation", 0, 1),
        ("Solve 2x + 3 = 7.", 0, 0),
        # A power ("log_3 x = 4 in exponential form" is 3^4 = x), never scientific notation.
        ("Solve log_3 x = 4 by writing it in exponential form.", 0, 0),
    ],
)
def test_the_asked_form_is_read(question: str, power: int, interval: int) -> None:
    assert asks_power_form(question) is bool(power)
    assert asks_interval(question) is bool(interval)
    assert asked_precision(question).power is bool(power)


def test_a_card_asked_in_scientific_notation_shows_a_power_of_ten() -> None:
    """Maths QA round 2 (a10): the working reached 1.28 x 10^4 and the card said P = 12800."""
    asked = asked_precision("Calculate it and write the answer in scientific notation.")
    assert _value(card_numbers(_card("P = 12800"), asked)) == r"P = 1.28 \times 10^{4}"
    assert _value(card_numbers(_card(r"1.28 \times 10^{4}"), asked)) == r"1.28 \times 10^{4}"
    shown = card_numbers(_card(r"0.00456\,\mathrm{m}"), asked)
    assert _value(shown) == r"4.56 \times 10^{-3}\,\mathrm{m}"
    # Asked nothing, a whole number stays whole.
    assert _value(card_numbers(_card("P = 12800"), RULE)) == "P = 12800"


def test_places_asked_in_scientific_notation_are_the_mantissa_s() -> None:
    asked = asked_precision("Give it to 1 decimal place in scientific notation.")
    assert number_latex(45600, asked) == r"4.6 \times 10^{4}"


@pytest.mark.parametrize(
    ("value", "interval"),
    [
        ("x < -3", r"(-\infty, -3)"),
        (r"x \le 4", r"(-\infty, 4]"),
        (r"-2 \le x < 5", "[-2, 5)"),
        (r"x < 1 \text{ or } x \ge 4", r"(-\infty, 1) \cup [4, \infty)"),
        (r"x \geq -\frac{1}{2}", r"[-\frac{1}{2}, \infty)"),
        ("3 > x", r"(-\infty, 3)"),
        ("5 > x > 2", "(2, 5)"),
        # No inequality of one variable: left as written.
        ("x = 3", None),
        ("x < y", None),
        ("x < 2 or y > 3", None),
    ],
)
def test_an_inequality_reads_as_its_interval(value: str, interval: str | None) -> None:
    assert as_interval(value) == interval


def test_a_solution_card_asked_in_interval_notation_shows_the_interval() -> None:
    """Maths QA round 2 (e06): "In interval notation, this is written as:" over x < -3."""
    shown = interval_cards(_card("x < -3", "verified: true"))
    assert shown == _card(r"(-\infty, -3)", "verified: true")


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        # Maths QA round 2 (ps01): the mean of 56/9 carded 6.22222 beside its median.
        (
            r"\bar{x} = 6.22222,\quad \text{median} = 6,\quad \text{mode} = 8,\quad "
            r"\text{range} = 6",
            r"\bar{x} = 6.22,\quad \text{median} = 6,\quad \text{mode} = 8,\quad "
            r"\text{range} = 6",
        ),
        (r"\bar{x} = 6.22222", r"\bar{x} = 6.22"),
        (r"\sigma = 2.3456\,\mathrm{cm}", r"\sigma = 2.35\,\mathrm{cm}"),
        # An expression is no value: as written.
        ("x = 2.5t + 3", "x = 2.5t + 3"),
    ],
)
def test_a_card_of_named_values_is_shown_by_the_rule(value: str, shown: str) -> None:
    assert _value(card_numbers(_card(value, "verified: true"), RULE)) == shown


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        # A form is no precision: the card keeps the figures its value has (review of #2716).
        (r"5.2 \times 10^{-4}", r"5.2 \times 10^{-4}"),
        (r"8 \times 10^{8}", r"8 \times 10^{8}"),
        ("12000", r"1.2 \times 10^{4}"),
        (r"0.000523\,\mathrm{m}", r"5.23 \times 10^{-4}\,\mathrm{m}"),
    ],
)
def test_a_form_asked_never_pads_a_card(value: str, shown: str) -> None:
    asked = asked_precision("Write it in scientific notation.")
    assert _value(card_numbers(_card(value), asked)) == shown


def test_an_exact_value_gains_no_decimal_for_a_form_alone() -> None:
    asked = asked_precision("Write it in scientific notation.")
    assert _value(card_numbers(_card(r"x = \frac{1}{3}"), asked)) == r"x = \frac{1}{3}"


def test_the_data_s_figures_keep_the_form_asked() -> None:
    from app.services.stem.rounding_rule import Precision, data_precision

    asked = asked_precision("To the correct number of significant figures, in scientific notation.")
    assert data_precision(asked, 2) == Precision(figures=2, power=True)


def test_the_card_pass_shows_the_interval_a_question_asks_for() -> None:
    """The finalize pass itself, not only its helper."""
    from types import SimpleNamespace

    from app.modules.chat.worked.card_numbers import format_card_numbers

    ctx = SimpleNamespace(
        user_message_content="Solve 5 - 2x > 11 and write the solution in interval notation.",
        verified_subject=None,
        worked=None,
        live_read=None,
        photo_uncertain=None,
    )
    state = SimpleNamespace(ctx=ctx, text=_card("x < -3", "verified: true"))
    assert _value(format_card_numbers(state)) == r"(-\infty, -3)"  # type: ignore[arg-type]


def test_tex_spacing_is_no_part_of_an_inequality() -> None:
    assert (
        as_interval(r"x \le -2 \quad \text{or} \quad x \ge 2") == r"(-\infty, -2] \cup [2, \infty)"
    )
    assert as_interval(r"x < -3\,") == r"(-\infty, -3)"


def test_a_checked_card_takes_the_form_with_its_own_figures() -> None:
    """A chemistry solver's checked card keeps its data's figures, shown in the form asked
    (review of #2716)."""
    asked = asked_precision("Find the mass of 2.50 mol of NaCl, in scientific notation.")
    card = _card(r"m = 146\,\mathrm{g}", "verified: true")
    shown = card_numbers(card, asked, keep_checked=True)
    assert _value(shown) == r"m = 1.46 \times 10^{2}\,\mathrm{g}"
    # With no form asked the checked card is as the solver wrote it.
    assert card_numbers(card, RULE, keep_checked=True) == card
