"""Diagrams fixed by the complete stated setup even without a model description."""

from __future__ import annotations

import math
import re

from app.modules.physics.display import given_number, plain_number
from app.modules.physics.extractors.counted_parts import counted_items
from app.modules.physics.extractors.energy import uniform_field
from app.modules.physics.extractors.surface_gravity import detect_gravity
from app.modules.physics.net_force import more_than_gravity
from app.modules.physics.scene_drawing.apparatus import powered_load
from app.modules.physics.scene_drawing.capacitor_network import capacitor_network
from app.modules.physics.scene_drawing.guards import free_release
from app.modules.physics.scene_drawing.internal_reflection import reflected_ray
from app.modules.physics.scene_drawing.mechanical_setups import (
    floating_cube,
    solved_motion,
    uniform_rotation,
)
from app.modules.physics.scene_drawing.round_motion import round_motion
from app.modules.physics.scene_drawing.setup import fall_window_seconds, setup_readings
from app.modules.physics.scene_drawing.standing import stated_standing
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec, SimulationVector
from app.modules.physics.schemas.simulation import SimulationAngle
from app.modules.physics.solvers.line_scenes import SEES_MOTION
from app.modules.physics.solvers.motion_scenes import vertical_scene
from app.modules.physics.solvers.si import params_in_si


def stated_scene(question: str, *, infer_launch: bool = False) -> SimulationBlockSpec | None:
    """Use every quantity once. No second body, alternative value or viewing window."""
    from app.modules.physics.scene_drawing.describe import conditional_setup, stated_launch

    if conditional_setup(question):
        return None
    stated = Stated.of(question)
    if any(g.dimension == dimension_of("degrees") for g in stated.left):
        ray = reflected_ray(stated)
        if ray is not None:
            return ray
    if (network := capacitor_network(stated)) is not None:
        return network
    if (cube := floating_cube(stated)) is not None:
        return cube
    if (rotation := uniform_rotation(stated)) is not None:
        return rotation
    values = {g.dimension: g.si for g in stated.left}
    if (
        not values
        or len(values) != len(stated.left)
        or any(v is None or not math.isfinite(v) or v <= 0 for v in values.values())
    ):
        return None
    if values.keys() == {dimension_of("N"), dimension_of("m"), dimension_of("degrees")}:
        return _work_vectors(question)
    if values.keys() == {dimension_of("m"), dimension_of("m/s")}:
        mode = stated_standing(stated)
        if mode is not None:
            return mode
    if not SEES_MOTION.search(question):
        return None
    if (motion := solved_motion(stated)) is not None:
        return motion
    if values.keys() == {dimension_of("V"), dimension_of("Ω")}:
        specs = powered_load(question)
        return specs[0] if len(specs) == 1 else None
    if dimension_of("m/s") in values or dimension_of("rad/s²") in values:
        return round_motion(stated) or (stated_launch(stated) if infer_launch else None)
    stated.take_gravity()
    dimensions = {g.dimension for g in stated.left}
    window = fall_window_seconds(question)
    if window is not None and values.get(dimension_of("s")) == window:
        dimensions.discard(dimension_of("s"))
    if dimensions == {dimension_of("kg"), dimension_of("m")}:
        return _release(stated, window)
    return None


# Bind the length to the drop itself. A length of a body, rope or incline is no height.
_DROP = re.compile(
    r"\b(?:fall(?:s|ing)?|fell|drops?|dropped|released)\s+(?:from\s+rest\s+)?"
    r"(?:(?:from|through|by)\s+)?(?:(?:a|the)\s+)?(?:(?:height|distance)\s+of\s+)?$",
    re.I,
)


def _release(stated: Stated, window: float | None) -> SimulationBlockSpec | None:
    # One body, and gravity alone: two balls or an electric force are another fall.
    if (
        not free_release(stated.text)
        or counted_items(stated.text)
        or more_than_gravity(stated.text.lower())
    ):
        return None
    length = next(g for g in stated.left if g.dimension == dimension_of("m"))
    mass = next(g.si for g in stated.left if g.dimension == dimension_of("kg"))
    height = length.si
    if not height or not mass or not _DROP.search(stated.text[: length.start]):
        return None
    if not uniform_field(stated.text.lower(), (height, "m")):
        return None  # g changes over the drop
    g = detect_gravity(stated.text)
    if g <= 0 or not math.isfinite(mass * g * height):
        return None
    duration = math.sqrt(2 * height / g)
    if window is not None:
        if not 0 < window <= duration:
            return None
        duration = window
    distance = height if window is None else 0.5 * g * duration * duration
    scene = vertical_scene(height, 0, g, duration, ground=True)
    if scene:
        scene.bodies[0].label = f"{given_number(mass)} kg"
        scene.alt = (
            f"A {given_number(mass)} kg body falls {given_number(distance)} m from rest. "
            f"After the drop, {plain_number(mass * g * distance)} J of potential energy "
            "has become kinetic energy."
        )
    return scene


def _work_vectors(question: str) -> SimulationBlockSpec | None:
    """A relative angle in displacement coordinates, independent of any world heading."""
    # The setup reader may remove the drawing request or read the parts
    # separately. Only draw a unique physical interpretation.
    readings = [params_in_si(i) for i in setup_readings(question) if i.physics_op == "work"]
    if not readings or any(p != readings[0] for p in readings):
        return None
    p = readings[0]
    if set(p) != {"F", "d", "angle"} or not 0 < p["angle"] < math.pi:
        return None
    angle = p["angle"]
    force = f"F = {given_number(p['F'])} N"
    distance = f"d = {given_number(p['d'])} m"
    label = f"{given_number(math.degrees(angle))}°"
    return SimulationBlockSpec(
        type="vector_sum",
        title="Force and displacement",
        vectors=[
            SimulationVector(anchor=[0, 0], dx=1, dy=0, label=distance, role="measure"),
            SimulationVector(
                anchor=[0, 0], dx=math.cos(angle), dy=math.sin(angle), label=force, stage=1
            ),
        ],
        angles=[
            SimulationAngle(
                vertex=[0, 0], start_deg=0, end_deg=math.degrees(angle), label=label, stage=1
            )
        ],
        x_min=min(-0.35, math.cos(angle) - 0.35),
        x_max=1.4,
        y_min=-0.4,
        y_max=1.35,
        alt=f"{force} at {label} relative to the displacement {distance}.",
    )
