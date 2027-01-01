"""Illustrate bound quantities with the same physical laws as the worked answers."""

import math

from app.modules.physics.scene_drawing.schematics.drawing import FRAMES, Drawing
from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.solver import solve_physics
from app.services.solving import SolveServiceError


def solved_scene(intent: PhysicsIntent) -> SimulationBlockSpec | None:
    try:
        scenes = solve_physics(intent).simulation_specs
    except SolveServiceError:
        return None
    return scenes[0] if len(scenes) == 1 else None


def concave(data: dict[str, float]) -> SimulationBlockSpec | None:
    if min(data.values()) <= 0 or math.isclose(data["d_obj"], data["focal"]):
        return None
    return solved_scene(
        PhysicsIntent(
            kind="optics", physics_op="image_distance", physics_params={**data, "mirror": 1.0}
        )
    )


def interface(data: dict[str, float]) -> SimulationBlockSpec | None:
    if min(data["n1"], data["n2"]) <= 0 or not 0 <= data["angle"] < math.pi / 2:
        return None
    return solved_scene(
        PhysicsIntent(
            kind="optics",
            physics_op="snell_refraction_angle",
            physics_params={**data, "angle": math.degrees(data["angle"])},
            physics_units={"angle": "degree"},
        )
    )


def orbit(data: dict[str, float]) -> SimulationBlockSpec | None:
    if not all(1e-12 <= v <= 1e12 for v in data.values()):
        return None
    return solved_scene(
        PhysicsIntent(
            kind="circular",
            physics_op="centripetal_force",
            physics_params={"m": data["mass"], "r": data["radius"], "v": data["speed"]},
        )
    )


def press(data: dict[str, float]) -> SimulationBlockSpec | None:
    if not all(1e-12 <= v <= 1e12 for v in data.values()):
        return None
    if data:
        intent = PhysicsIntent(kind="fluids", physics_op="hydraulic_force", physics_params=data)
        force = solve_physics(intent).quantities[0].value
        areas = (data["A1"], data["A2"])
        widths = [max(10, 56 * math.sqrt(a / max(areas))) for a in areas]
        labels = [f"{a:.4g} m²" for a in areas]
        source, result = f"Input   {data['F1']:.4g} N", f"Output   {force:.4g} N"
        alt = (
            f"An input force of {data['F1']:g} N transmits equal pressure to the other "
            f"piston, giving {force:g} N."
        )
    else:
        widths = [28.0, 56.0]
        labels = ["Small", "Large"]
        source, result = "Less force", "More force"
        alt = (
            "The same pressure acts across both pistons. The larger area gives more force "
            "but moves a shorter distance."
        )
    d = Drawing()
    for x, w, label in zip((74, 246), widths, labels, strict=True):
        d.line((x - w, 58), (x - w, 155), (x + w, 155), (x + w, 58), ink="muted")
        d.line((x - w, 85), (x + w, 85), width=6)
        d.label(x, 111, label)
    d.line((74 + widths[0], 141), (246 - widths[1], 141), ink="secondary", width=6)
    d.arrow((74, 34), (74, 77))
    d.arrow((246, 77), (246, 34), "secondary")
    d.label(74, 23, source, "primary")
    d.label(246, 23, result, "secondary")
    d.label(160, 182, "Equal pressure · schematic")
    return d.scene("Hydraulic press", alt)


def longitudinal(data: dict[str, float]) -> SimulationBlockSpec | None:
    spacing, cycles, time = data["wavelength"], data["cycles"], data["duration"]
    direction = data.get("direction", 1)
    travel = "right" if direction > 0 else "left"
    if not all(1e-9 <= v <= 1e9 for v in (spacing, cycles, time)) or not cycles.is_integer():
        return None
    d = Drawing()
    d.label(160, 18, f"λ = {spacing:g} m    ·    f = {cycles / time:.4g} Hz")
    d.arrow((160 - 78 * direction, 42), (160 + 78 * direction, 42), "secondary")
    d.line((18, 90), (302, 90), ink="muted")
    # A 2-wavelength window. Each marker oscillates around a fixed site.
    for i in range(15):
        x = 34 + 18 * i
        d.walk(
            [
                (x + 11 * math.sin(math.tau * (i / 7 - direction * j / FRAMES)), 90, 3)
                for j in range(FRAMES)
            ],
            "secondary" if i == 7 else "primary",
        )
    d.arrow((160, 123), (140, 123))
    d.arrow((160, 123), (180, 123))
    d.label(160, 150, "Coils move along the spring")
    d.label(160, 177, f"Compression travels {travel}", "secondary")
    return d.scene(
        "Longitudinal wave",
        f"Each coil moves back and forth along the spring. "
        f"Compressions move {travel}, {spacing:g} metres apart. One cycle shown in slow motion.",
    )
