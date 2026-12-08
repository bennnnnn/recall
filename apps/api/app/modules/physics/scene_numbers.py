"""A physics picture's numbers, written short.

A projectile's 100-point path was written to 17 digits a number, about 8 KB a reply, saved
with the message and streamed (live chat, 2026-12-07). Six significant figures is a millionth
of the value, far below a pixel.
"""

from __future__ import annotations

_SCENE_FIGURES = 6


def compact(value: object) -> object:
    """``value`` with every float in it to six significant figures; integers, booleans,
    strings and None as they are."""
    if isinstance(value, float):
        return float(f"{value:.{_SCENE_FIGURES}g}")
    if isinstance(value, dict):
        return {key: compact(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [compact(item) for item in value]
    return value
