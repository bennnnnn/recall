"""Every answer card's number by one rule (owner, 2026-11-18): two places, whole numbers
whole, written in full below 10^9, a power of ten only past it or below 0.001."""

from __future__ import annotations

import pytest

from app.services.stem.rounding_rule import Precision, asked_precision, number_latex


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (2.453, "2.45"),
        (2.456, "2.46"),
        (2.4, "2.40"),
        (2.199, "2.20"),
        (2.09, "2.09"),
        (2.675, "2.68"),  # a 5 rounds up, on the number as written
        (19394.567, "19394.57"),
        (1500.0, "1500"),
        (109324.04, "109324.04"),  # the owner's chat: never 1.09 x 10^5
        (1093.2404, "1093.24"),
        (999999999.4, "999999999.40"),
        (0.05, "0.05"),
        (0.0567, "0.0567"),  # two places would leave one figure
        (0.4551, "0.46"),  # two places below 1 too (owner, 2026-11-25)
        (0.27, "0.27"),  # exact at two places
        (0.00123, "0.00123"),
        (-4.8333, "-4.83"),
        (0.0, "0"),
        (6.022e23, "6.02 \\times 10^{23}"),
        (1.602e-19, "1.60 \\times 10^{-19}"),
        (1e9, "1.00 \\times 10^{9}"),
    ],
)
def test_the_rule(value: float, shown: str) -> None:
    assert number_latex(value) == shown


@pytest.mark.parametrize(
    ("asked", "value", "shown"),
    [
        ("Give the answer to 1 decimal place.", 18.5185, "18.5"),
        ("to 3 d.p.", 2.0, "2.000"),
        ("correct to 3 significant figures", 109324.04, "109000"),
        ("to 2 s.f.", 6.022e23, "6.0 \\times 10^{23}"),
        ("don't round it", 2.4567891, "2.4567891"),
        ("give me the exact value", 1.6e-19, "1.6 \\times 10^{-19}"),
        ("what is the speed?", 18.5185, "18.52"),
    ],
)
def test_the_precision_the_question_asks_wins(asked: str, value: float, shown: str) -> None:
    assert number_latex(value, asked_precision(asked)) == shown


def test_no_ask_is_the_rule() -> None:
    assert asked_precision("How far does it go?") == Precision()


@pytest.mark.parametrize(
    ("said", "precision"),
    [
        ("1 digit", Precision(places=1)),  # the owner's chat: after 3.13 m/s, 3.1 m/s
        ("one digit", Precision(places=1)),
        ("2 sig figs", Precision(figures=2)),
        ("round it to 1 dp", Precision(places=1)),
        ("to 3 decimal places please", Precision(places=3)),
        ("what about 2 digits?", Precision(places=2)),
        ("make it 1 decimal", Precision(places=1)),
        ("and to 3 s.f.?", Precision(figures=3)),
        ("no rounding", Precision(unrounded=True)),
        ("ok 2 dp", Precision(places=2)),
        ("can you do 3 sig figs", Precision(figures=3)),
        ("to the nearest whole number", Precision(places=0)),
    ],
)
def test_a_precision_said_alone(said: str, precision: Precision) -> None:
    from app.services.stem.rounding_rule import precision_only

    assert precision_only(said) == precision
    assert asked_precision(said) == precision


@pytest.mark.parametrize(
    "said",
    [
        "Explain 2 sig figs",
        "why 1 digit?",
        "what does 2 dp mean?",
        "give me a 3 digit number",
        "Round 3.456 to 1 dp",
        "is 2 sig figs enough?",
        "A 2 digit number has digits that add up to 9. Find it.",
        "How far does it go?",
        "exact answer",  # √2, never its decimal
    ],
)
def test_a_message_that_asks_more_than_a_precision(said: str) -> None:
    from app.services.stem.rounding_rule import precision_only

    assert precision_only(said) is None


@pytest.mark.parametrize(
    "question",
    [
        "A trolley travels a distance of 4.345 m in a time of 1.2 s. What is its average "
        "speed? Give the answer to the correct number of significant figures.",
        "1. A trolley travels 4.345 m in 1.20 s. Give it to an appropriate number of sig figs.",
    ],
)
def test_the_data_s_precision_is_asked_and_left_to_the_solver(question: str) -> None:
    """Which figures are the data's is the solver's to say (review of #2604: a list's "1."
    read as data showed a checked 3.62 m/s as "4 m/s")."""
    from app.services.stem.rounding_rule import RULE, data_precision

    asked = asked_precision(question)
    assert asked == Precision(data=True)
    assert data_precision(asked, 2) == Precision(figures=2)
    assert data_precision(asked, 0) == RULE


@pytest.mark.parametrize(
    ("digits", "figures"), [("1.20", 3), ("0.050", 2), ("12", 2), ("3000", 0), ("4.345", 4)]
)
def test_a_number_is_written_to_its_figures(digits: str, figures: int) -> None:
    from app.services.stem.rounding_rule import written_figures

    assert written_figures(digits) == figures


@pytest.mark.parametrize(
    ("digits", "figures"),
    [
        # Its sign and its power of ten are no figures (review of #2604).
        ("2.0e-6", 2),
        ("3.50e4", 3),
        ("-5.0", 2),
        ("2e3", 1),
        ("−7.10", 3),
        ("+0.0050", 2),
    ],
)
def test_a_number_s_figures_are_its_mantissa_s(digits: str, figures: int) -> None:
    from app.services.stem.rounding_rule import written_figures

    assert written_figures(digits) == figures
