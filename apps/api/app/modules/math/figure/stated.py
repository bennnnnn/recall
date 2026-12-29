"""How a figure reads what the question states: an angle's corner, two values that agree."""

from __future__ import annotations

# Two stated values that differ by less than this share are one value, rounded twice.
_TOLERANCE = 1e-4


def angle_corner(name: str) -> str:
    """ "A" for angle A; the middle letter of "ABC" (the angle at B)."""
    letters = name.strip()
    return letters[1] if len(letters) == 3 else letters[:1]


def agrees(a: float, b: float) -> bool:
    return abs(a - b) <= _TOLERANCE * max(1.0, abs(b))
