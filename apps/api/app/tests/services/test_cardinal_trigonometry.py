"""Exact cardinal zeros do not turn nearby or small scientific values into zero."""

import math

import pytest

from app.services.law_binding.expression import Notation, evaluate

_NOTATION = Notation(constants={}, number=str)


@pytest.mark.parametrize("angle", [math.pi / 2, -math.pi / 2, 3 * math.pi / 2])
def test_cardinal_work_is_exact_zero(angle: float) -> None:
    assert evaluate("F*d*cos(angle)", {"F": 10, "d": 5, "angle": angle}, _NOTATION) == 0


@pytest.mark.parametrize("angle", [math.nextafter(math.pi / 2, 0), 1e100])
def test_noncardinal_angle_keeps_its_cosine(angle: float) -> None:
    assert evaluate("cos(angle)", {"angle": angle}, _NOTATION) == math.cos(angle)


def test_tiny_work_keeps_its_scale() -> None:
    assert evaluate("F*d*cos(angle)", {"F": 1e-30, "d": 2, "angle": 0}, _NOTATION) == 2e-30
