"""Trig values at exact cardinal angles, without erasing nearby small quantities."""

import math


def cosine(radians: float) -> float:
    # Limit exact zeros to one turn on either side. At large arguments, floating
    # division by pi/2 can look integral even though the angle is not cardinal.
    if radians in (math.pi / 2, -math.pi / 2, 3 * math.pi / 2, -3 * math.pi / 2):
        return 0.0
    return math.cos(radians)
