"""Wiring and measurements of two-winding transformers and series diode circuits."""

import math

from app.modules.physics.scene_drawing.schematics.drawing import FRAMES, Drawing
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.schemas.schematic import Ink


def transformer(data: dict[str, float]) -> SimulationBlockSpec | None:
    p, s = data["primary_turns"], data["secondary_turns"]
    if not p.is_integer() or not s.is_integer():
        return None
    d = Drawing()
    for x in (156, 164):
        d.line((x, 41), (x, 145), width=3, ink="muted")
    windings: tuple[tuple[str, float, int, Ink], ...] = (
        ("primary", p, 1, "primary"),
        ("secondary", s, -1, "secondary"),
    )
    for side, turns, sign, ink in windings:
        x = 160 - sign * 31
        end = 160 - sign * 122
        d.label(160 - sign * 79, 17, side.capitalize(), ink)
        d.label(160 - sign * 79, 32, f"{turns:g} turns")
        d.line((end, 46), (x, 46), ink=ink)
        d.line((end, 140), (x, 140), ink=ink)
        for j in range(6):
            y = 46 + 94 * j / 6
            d.line(
                *[
                    (
                        x + sign * 11 * math.sin(i * math.pi / 14),
                        y + 94 / 12 * (1 - math.cos(i * math.pi / 14)),
                    )
                    for i in range(15)
                ],
                ink=ink,
                width=2.2,
            )
        for name, unit, y in (("voltage", "V", 84), ("current", "A", 106)):
            value = data.get(f"{side}_{name}")
            if value:
                d.label(160 - sign * 89, y, f"{value:.5g} {unit}", ink)
    d.label(160, 166, f"Voltage ratio   {s:g} / {p:g} = {s / p:.4g}")
    d.label(160, 188, "Ideal transformer · coils symbolic", "muted")
    return d.scene(
        "Transformer windings",
        f"The primary has {p:g} turns, the secondary {s:g}. "
        f"The secondary to primary voltage ratio is {s / p:.4g}.",
    )


def diode(data: dict[str, float]) -> SimulationBlockSpec | None:
    v, drop, r = data["supply"], data["drop"], data["resistance"]
    if drop >= v:
        return None
    d = Drawing()
    d.line((41, 88), (41, 54), (96, 54))
    d.line(
        (96, 54),
        *[(101 + i * 9, 54 + (-1 if i % 2 else 1) * 8) for i in range(8)],
        (169, 54),
        (207, 54),
    )
    d.line((207, 39), (232, 54), (207, 69), (207, 39), ink="primary", width=2.5)
    d.line((232, 39), (232, 69), ink="primary", width=2.5)
    d.line((232, 54), (283, 54), (283, 141), (41, 141), (41, 102))
    d.line((24, 88), (58, 88), width=2.5)
    d.line((32, 102), (50, 102), width=2.5)
    d.label(21, 81, "+")
    d.label(21, 114, "\u2212")
    d.label(80, 100, f"{v:g} V")
    d.label(133, 28, f"{r:g} Ω")
    d.label(219, 28, f"{drop:g} V", "primary")
    d.label(219, 89, "Diode", "primary")
    d.arrow((190, 125), (135, 125), "secondary")
    d.label(161, 111, f"{(v - drop) * 1000 / r:.4g} mA", "secondary")
    d.label(160, 177, "Forward bias · conventional current")
    # Equal intervals along the four wire sections. The marker vanishes
    # over symbols so it cannot erase a component or cross a battery plate.
    for k in range(4):
        points: list[tuple[float, float, float]] = []
        for i in range(FRAMES):
            t = ((i / FRAMES + k / 4) % 1) * 658
            if t < 242:
                x, y = 41 + t, 54.0
            elif t < 329:
                x, y = 283.0, 54 + t - 242
            elif t < 571:
                x, y = 283 - (t - 329), 141.0
            else:
                x, y = 41.0, 141 - (t - 571)
            hidden = (y == 54 and (94 < x < 171 or 205 < x < 235)) or (x == 41 and 85 < y < 105)
            points.append((x, y, 0 if hidden else 3))
        d.walk(points, "secondary")
    return d.scene(
        "Series diode circuit",
        f"A {v:g} V source drives a {r:g} ohm series resistor "
        f"and a forward diode with {drop:g} V drop. Current flows clockwise.",
    )
