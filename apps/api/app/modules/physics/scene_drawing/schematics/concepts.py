"""Qualitative setups with explicit geometry, no invented numerical givens."""

import math

from app.modules.physics.scene_drawing.schematics.drawing import FRAMES, Drawing
from app.modules.physics.schemas import SimulationBlockSpec


def convection(left: bool) -> SimulationBlockSpec:
    d = Drawing()
    hot, cold = (68, 252) if left else (252, 68)
    sign = 1 if left else -1
    d.line((28, 35), (28, 160), (292, 160), (292, 35))
    d.line((29, 39), (291, 39), ink="muted")
    d.line((hot - 31, 167), (hot + 31, 167), ink="primary", width=5)
    d.label(hot, 188, "Heat", "primary")
    d.label(hot, 23, "Warm · rises", "primary")
    d.label(cold, 23, "Cool · sinks", "secondary")
    d.arrow((hot, 115), (hot, 77))
    d.arrow((cold, 77), (cold, 115), "secondary")
    d.arrow((160 - 27 * sign, 64), (160 + 27 * sign, 64))
    d.arrow((160 + 27 * sign, 133), (160 - 27 * sign, 133), "secondary")
    for i in range(10):
        path = []
        for frame in range(FRAMES):
            angle = math.tau * (frame / FRAMES + i / 10)
            path.append((160 - sign * 108 * math.cos(angle), 99 - 48 * math.sin(angle), 3.0))
        d.walk(path, "ink")
    return d.scene(
        "Convection in a fluid",
        f"Fluid rises above the heater on the {'left' if left else 'right'}, "
        "crosses at the top, cools and sinks on the opposite side, then returns along the base.",
    )


def split_magnet() -> SimulationBlockSpec:
    d = Drawing()
    d.label(160, 20, "Each piece has both poles")
    for x in (84, 236):
        d.line((x - 51, 79), (x + 51, 79), (x + 51, 120), (x - 51, 120), (x - 51, 79))
        d.line((x, 79), (x, 120), ink="muted")
        d.label(x - 25, 104, "N", "primary")
        d.label(x + 25, 104, "S", "secondary")
        for sign in (-1, 1):
            y = 100 + sign * 53
            d.line(
                (x - 51, 100),
                (x - 63, 100),
                (x - 63, y),
                (x + 63, y),
                (x + 63, 100),
                (x + 51, 100),
                ink="muted",
            )
            d.arrow((x - 15, y), (x + 15, y))
        d.arrow((x + 13, 99), (x - 13, 99), "secondary")
    d.label(160, 184, "Separated pieces · outside N to S")
    return d.scene(
        "Cutting a bar magnet",
        "Each separated half is a dipole. In this example each north pole is on the left. "
        "The field outside runs from north to south and returns inside.",
    )


def coil() -> SimulationBlockSpec:
    d = Drawing()
    d.label(160, 16, "Example · conventional current")
    d.line((27, 70), (293, 70), (293, 128), (27, 128), (27, 70), ink="muted")
    d.label(44, 103, "N", "primary")
    d.label(276, 103, "S", "secondary")
    # Front segments carry current upwards, giving a leftward axial field.
    for i in range(7):
        x = 77 + i * 27
        d.arrow((x, 142), (x, 56), "primary")
        if i < 6:
            d.line((x, 56), (x + 27, 142), ink="muted", width=1)
    d.arrow((210, 36), (110, 36), "secondary")
    d.label(67, 40, "Field", "secondary")
    d.label(160, 164, "Front of coil · current upwards", "primary")
    d.label(160, 186, "Reverse current to swap poles")
    return d.scene(
        "Electromagnet",
        "Example side view. Current flows up the front of the turns and down the back. "
        "The field inside points left, making the left end north and the right end south.",
    )
