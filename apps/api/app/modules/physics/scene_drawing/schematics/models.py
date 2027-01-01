"""Qualitative models. Coordinates are illustrative and carry no measured values."""

import math

from app.modules.physics.scene_drawing.schematics.drawing import FRAMES, Drawing
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.schemas.schematic import Ink


def matter() -> SimulationBlockSpec:
    """Compare motion across phases of one substance on a single clock."""
    d = Drawing()
    for i, name in enumerate(("Solid", "Liquid", "Gas")):
        x = 54 + 106 * i
        d.label(x, 19, name)
        d.line((x - 43, 36), (x - 43, 119), (x + 43, 119), (x + 43, 36), (x - 43, 36), ink="muted")
        for j in range(5):
            frames: list[tuple[float, float, float]] = []
            for k in range(FRAMES):
                t = math.tau * k / FRAMES
                a = t + math.tau * j / 5
                if i == 0:
                    dx, y = (
                        18 * (j % 3 - 1) + 2 * math.sin(3 * a),
                        105 - 18 * (j // 3) + 2 * math.cos(4 * a),
                    )
                elif i == 1:
                    dx, y = 25 * math.cos(a), 94 + 14 * math.sin(a) + 3 * math.cos(3 * a)
                else:
                    dx, y = 34 * math.sin(2 * a), 77 + 32 * math.cos(3 * a)
                frames.append((x + dx, y, 5))
            d.walk(frames)
    d.arrow((30, 136), (141, 136))
    d.arrow((179, 136), (290, 136))
    d.label(81, 154, "Melting", "primary")
    d.label(237, 154, "Evaporation", "primary")
    d.arrow((141, 169), (30, 169), "secondary")
    d.arrow((290, 169), (179, 169), "secondary")
    d.label(81, 188, "Freezing", "secondary")
    d.label(237, 188, "Condensation", "secondary")
    return d.scene(
        "Particle model",
        "Heating can melt a solid and evaporate a liquid. Cooling can condense a gas and freeze a liquid. Particles vibrate in place, slide past neighbours or move freely. Spacing is illustrative.",
    )


def prism() -> SimulationBlockSpec:
    """Illustrate normal dispersion with a triangular prism, apex above the beam."""
    d = Drawing()
    d.line((70, 162), (144, 23), (218, 162), (70, 162), ink="muted", width=2)
    d.label(45, 71, "White")
    d.arrow((10, 88), (109.4, 88), "ink")
    rays: tuple[tuple[str, int, int, Ink], ...] = (
        ("Red", 102, 133, "primary"),
        ("Violet", 108, 175, "secondary"),
    )
    for label, y, end, ink in rays:
        x = 144 + (y - 23) * 74 / 139
        d.line((109.4, 88), (x, y), ink=ink, width=2)
        d.arrow((x, y), (286, end), ink)
        d.label(268, end - 12, label, ink)
    d.label(144, 186, "Base")
    return d.scene(
        "Dispersion · schematic",
        "A white ray enters glass. Both rays deviate toward the base. Violet deviates more than red. The paths show relative bending, not measured angles.",
    )
