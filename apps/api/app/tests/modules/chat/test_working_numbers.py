"""The one "is this written number a rounding of v?" check and its edge flags."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.tex_spread import half_place
from app.modules.chat.worked.working_numbers import (
    half_last_place,
    rounds_to,
    shown_number,
    within_rounding,
)


@pytest.mark.parametrize(
    ("places", "half"),
    [(0, 0.5), (1, 0.05), (2, 0.005), (-2, 50.0)],
)
def test_half_last_place_is_half_the_last_written_place(places: int, half: float) -> None:
    assert half_last_place(places) == pytest.approx(half)


@pytest.mark.parametrize(
    ("value", "written", "held"),
    [
        (14.339, "14.34", True),
        (14.345, "14.34", True),  # the edge itself, a float's error allowed
        (14.346, "14.34", False),
        (50.0, "49", False),
        (-4.8, "-4.8", True),
        (-4.8, "4.8", False),  # signed by default
    ],
)
def test_rounds_to_holds_a_value_to_its_written_places(
    value: float, written: str, held: bool
) -> None:
    assert rounds_to(value, written) is held


def test_rounds_to_unsigned_holds_the_size() -> None:
    assert rounds_to(-4.8, "4.8", signed=False)
    assert not rounds_to(-4.8, "-4.8", signed=False)


def test_rounds_to_noise_widens_the_edge() -> None:
    edge = 1.0 + 0.5 * (1 + 1e-9) + 5e-13
    assert not rounds_to(edge, "1")
    assert rounds_to(edge, "1", noise=1e-12)


def test_within_rounding_takes_its_places() -> None:
    assert within_rounding(120.004, 120.0, 2)
    assert not within_rounding(120.006, 120.0, 2)


@pytest.mark.parametrize(("number", "half"), [("4.82", 0.005), ("1.6e-19", 5e-21), ("3", 0.5)])
def test_half_place_reads_a_power_of_ten(number: str, half: float) -> None:
    assert half_place(number) == pytest.approx(half)


def test_shown_number_reads_its_rounding() -> None:
    assert shown_number("14.8") == pytest.approx((14.8, 0.05))
    assert shown_number("1670") == pytest.approx((1670.0, 5.0))
    assert shown_number("40") == pytest.approx((40.0, 0.5))
