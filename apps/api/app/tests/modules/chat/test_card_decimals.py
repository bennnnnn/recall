"""An exact card shows the decimal the question asks for (maths QA round, 2026-12-02):
"Solve 2x^2 + 3x - 4 = 0 … to 2 decimal places" got a checked card in surds alone."""

from __future__ import annotations

import pytest

from app.modules.chat.card_decimals import with_asked_decimals
from app.modules.chat.card_numbers import card_numbers
from app.services.rounding_rule import RULE, Precision, asked_precision

TWO_PLACES = asked_precision("Give your answers to 2 decimal places.")
THREE_PLACES = asked_precision("Give your answer to 3 decimal places.")
THREE_FIGURES = asked_precision("to 3 significant figures")


@pytest.mark.parametrize(
    ("body", "precision", "expected"),
    [
        (
            "verified: true\nx = \\frac{\\sqrt{41}}{4} - \\frac{3}{4} \\text{ or } "
            "x = - \\frac{\\sqrt{41}}{4} - \\frac{3}{4}\n",
            TWO_PLACES,
            "verified: true\nx = \\frac{\\sqrt{41}}{4} - \\frac{3}{4} \\approx 0.85 \\text{ or } "
            "x = - \\frac{\\sqrt{41}}{4} - \\frac{3}{4} \\approx -2.35\n",
        ),
        (
            "verified: true\nx = \\log_{5} 20\n",
            THREE_PLACES,
            "verified: true\nx = \\log_{5} 20 \\approx 1.861\n",
        ),
        (
            "verified: true\nx = 2 - \\sqrt{3}",
            THREE_FIGURES,
            "verified: true\nx = 2 - \\sqrt{3} \\approx 0.268",
        ),
        ("verified: true\n\\frac{5}{4}", TWO_PLACES, "verified: true\n\\frac{5}{4} \\approx 1.25"),
        (
            "verified: false\nx = \\frac{1}{3}",
            TWO_PLACES,
            "verified: false\nx = \\frac{1}{3} \\approx 0.33",
        ),
    ],
)
def test_exact_card_gains_the_decimal_asked(body: str, precision: Precision, expected: str) -> None:
    assert with_asked_decimals(body, precision) == expected


@pytest.mark.parametrize(
    ("body", "precision"),
    [
        # Nothing asked: the exact answer is the answer.
        ("verified: true\nx = \\frac{\\sqrt{41}}{4} - \\frac{3}{4}", RULE),
        # Already a decimal, a plain number, a unit, a list or a letter.
        ("verified: true\nx = \\sqrt{2} \\approx 1.41", TWO_PLACES),
        ("verified: true\nx = 5", TWO_PLACES),
        ("verified: true\nV = 96\\pi\\,\\mathrm{cm}^{3}", TWO_PLACES),
        ("verified: false\n(5, -5, 5)", TWO_PLACES),
        ("verified: true\nx = \\frac{7}{5}, y = - \\frac{2}{3}", TWO_PLACES),
        ("verified: true\nA = 25\\pi,\\quad C = 10\\pi", TWO_PLACES),
        ("verified: true\nx = -\\frac{1}{1000}", TWO_PLACES),
        ("verified: true\nx = 1.5 \\times 10^{3}", TWO_PLACES),
        ("verified: true\n2 x \\left(x - 2\\right) \\left(x + 2\\right)", TWO_PLACES),
    ],
)
def test_card_left_alone(body: str, precision: Precision) -> None:
    assert with_asked_decimals(body, precision) == body


def test_a_plain_root_stays_beside_an_exact_one() -> None:
    """Review (#2689): "x = 1/3 or x = 1" to 2 dp is "x = 1/3 ≈ 0.33 or x = 1"."""
    body = "verified: true\nx = \\frac{1}{3} \\text{ or } x = 1"
    assert with_asked_decimals(body, TWO_PLACES) == (
        "verified: true\nx = \\frac{1}{3} \\approx 0.33 \\text{ or } x = 1"
    )


def test_checked_card_in_reply_gains_decimal() -> None:
    reply = (
        "**Answer**\n\n```answer\nverified: true\n"
        "x = \\frac{\\sqrt{41}}{4} - \\frac{3}{4} \\text{ or } x = - \\frac{\\sqrt{41}}{4} - \\frac{3}{4}\n```\n"
    )
    out = card_numbers(reply, TWO_PLACES, keep_checked=True)
    assert "\\approx 0.85 \\text{ or }" in out
    assert out.rstrip().endswith("\\approx -2.35\n```")
