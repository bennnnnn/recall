"""Scale drawings from readings, with measurement roles held to the source."""

import math

from app.modules.physics.scene_drawing.schematics.drawing import Drawing
from app.modules.physics.schemas import SimulationBlockSpec


def levels(data: dict[str, float]) -> SimulationBlockSpec | None:
    a, b = data["before"] * 1e6, data["after"] * 1e6
    if not 0 <= a < b <= 1e7 or b < 1e-5:
        return None
    d = Drawing()
    for x, v, name in ((78, a, "Before"), (242, b, "After")):
        d.label(x, 15, name)
        d.label(x, 31, f"{v:.5g} mL", "primary")
        d.line((x - 34, 40), (x - 34, 155), (x + 34, 155), (x + 34, 40))
        d.line((x - 42, 159), (x + 42, 159), width=3)
        for i in range(11):
            y = 155.0 - i * 10
            d.line((x - 34, y), (x - 34 + (13 if i % 5 == 0 else 7), y), ink="muted", width=1)
        y = 155 - 100 * v / b
        d.line((x - 32, y), (x + 32, y), ink="primary", width=3)
    d.arrow((131, 106), (189, 106), "secondary")
    d.label(160, 184, f"Change   +{b - a:.5g} mL", "secondary")
    return d.scene(
        "Cylinder readings",
        f"Level rises from {a:.5g} to {b:.5g} mL. The change is {b - a:.5g} mL.",
    )


def _ticks(d: Drawing, positions: list[float], y: int, direction: int) -> None:
    points: list[tuple[float, float]] = []
    for i, x in enumerate(positions):
        points.extend([(x, y), (x, y + direction * (15 if i % 5 == 0 else 8)), (x, y)])
    for start in range(0, len(points), 117):
        d.line(*points[max(0, start - 1) : start + 117], width=1.1)


def vernier(data: dict[str, float]) -> SimulationBlockSpec | None:
    main, step = data["main"] * 1000, data["step"] * 1000
    error = data["error"] * 1000 if "error" in data else None
    if not data["division"].is_integer():
        return None
    k = int(data["division"])
    if not (
        0 <= main <= 1e5 and math.isclose(main, round(main), abs_tol=1e-8) and 0.02 <= step <= 0.5
    ):
        return None
    divisions = round(1 / step)
    if not math.isclose(divisions * step, 1) or not 0 <= k < divisions:
        return None
    reading = main + k * step
    corrected = reading - (error or 0)
    if corrected < 0 or (error is not None and abs(error) >= 1):
        return None
    d = Drawing()
    spacing = 248 / divisions
    x = 36 + k * spacing
    d.label(160, 16, "Main scale · 1 mm per division")
    _ticks(d, [36 + i * spacing for i in range(divisions + 1)], 65, -1)
    _ticks(d, [36 + (k * step + i * (1 - step)) * spacing for i in range(divisions + 1)], 87, 1)
    d.label(36, 40, f"{main:g} mm")
    d.label(284, 40, f"{main + divisions:g} mm")
    d.line((x, 48), (x, 104), ink="primary", width=2.2)
    d.label(160, 123, f"Division {k} aligned   ·   {step:g} mm least count", "primary")
    d.label(160, 148, f"Reading   {reading:g} mm")
    if error is not None:
        d.label(160, 166, f"Zero error   {error:+g} mm", "muted")
        d.label(160, 188, f"Corrected   {corrected:g} mm", "secondary")
    return d.scene(
        "Direct vernier",
        f"On a 1 mm main scale the reading is {main:g} mm plus {k} times {step:g} mm. "
        + (
            f"After zero correction, {corrected:g} mm."
            if error is not None
            else f"Reading {reading:g} mm."
        ),
    )
