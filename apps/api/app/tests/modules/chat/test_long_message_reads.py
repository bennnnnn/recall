"""A turn's reading of its message grows with the message, never with its square.

The pool gives a read a few seconds and then drops all of it: on a worksheet near the 32,000
characters a message may hold, the turn kept no subject, no plan and no solve. A price word was
looked for from the text's start before every number, and a run of blanks was read again from
each of its blanks.
"""

from __future__ import annotations

import time

import pytest

from app.core.config import Settings
from app.core.readings import begin_turn
from app.modules.chat.turn_prep.reading import ask_turn_readings
from app.modules.math.root_aggregate_request import root_aggregate_request
from app.modules.physics.givens import PHYSICS_UNITS
from app.services.law_binding.fit import read_givens

# They assert on the wall clock, so CI runs them alone (``test_wall_clock_marks``).
pytestmark = pytest.mark.wall_clock

_WORKSHEET = (
    "1. A car travels 120 km in 2 hours. What is its average speed in km/h?\n"
    "2. Solve 3x + 5 = 20.\n"
    "3. How many moles are in 58.5 g of NaCl?\n"
)


def _seconds(unit: str, size: int) -> float:
    text = (unit * (size // len(unit) + 1))[:size]
    best = float("inf")
    for _ in range(2):
        begin_turn()
        start = time.perf_counter()
        ask_turn_readings(
            text,
            prior_user=None,
            prior_model=None,
            lesson_active=False,
            has_image_attachment=False,
            settings=Settings(),
        )
        best = min(best, time.perf_counter() - start)
    return best


@pytest.mark.parametrize(
    "unit", [_WORKSHEET, "12.5, 13.1, 14.8, 15.2\n", "$x^2 = 4$ and 7 kg. ", " ", "\n"]
)
def test_four_times_the_message_takes_about_four_times_as_long(unit: str) -> None:
    _seconds(unit, 500)  # imports and caches
    # Linear is 4, a square 16.
    assert _seconds(unit, 32_000) < 9 * max(_seconds(unit, 8_000), 0.01)


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("it costs 5 and weighs 2 kg", [2]),
        ("the price of   12, and 3 kg", [3]),
        ("$4 for 3 kg", [3]),
        ("the price rose after 7 days", [7]),
    ],
)
def test_a_price_is_still_no_given(text: str, values: list[float]) -> None:
    assert [given.value for given in read_givens(text, PHYSICS_UNITS)] == values


def test_a_root_sum_is_still_read_after_blanks() -> None:
    asked = root_aggregate_request("Solve x^2 - 5x + 6 = 0  ,   then find the sum of the roots.")
    assert asked is not None
    assert (asked.equation_request, asked.operations) == ("Solve x^2 - 5x + 6 = 0", ("sum",))
