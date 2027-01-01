"""Wave optics figures from the same angles and screen distances as the solution."""

from __future__ import annotations

import math

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.display import given_number, plain_number
from app.modules.physics.schemas import OpticsRay, SimulationAngle, SimulationBlockSpec
from app.modules.physics.solvers.optics_scenes import interface_scene


def brewster_scene(n1: float, n2: float, angle: float) -> list[SimulationBlockSpec]:
    """At Brewster incidence the reflected and transmitted beams are perpendicular."""
    if n1 == n2 or not 0.1 < angle < 89.9:
        return []
    transmitted = 90 - angle
    label = f"{plain_number(angle)}°"
    media = (f"n = {given_number(n1)}", f"n = {given_number(n2)}")
    scenes = interface_scene(
        angle,
        transmitted,
        media,
        asked="incident",
        alt=(
            f"At Brewster's angle {label}, the reflected ray at {label} is perpendicular "
            f"to the transmitted ray at {plain_number(transmitted)}° from the normal."
        ),
    )
    scene = scenes[0]
    scene.title = "Brewster's angle"
    scene.title_key = None
    if scene.optics is None:
        return []
    x, y = scene.optics.rays[0].points[0]
    scene.optics.rays.append(OpticsRay(points=[[0.0, 0.0], [-x, y]]))
    scene.angles.append(
        SimulationAngle(vertex=[0.0, 0.0], start_deg=90 - angle, end_deg=90, label=label)
    )
    return scenes


def slit_pattern(scale: float, *, double: bool) -> list[GraphBlockSpec]:
    """Fraunhofer intensity at small angles. One scale is a fringe spacing or
    the distance from the centre to the first minimum, in metres."""
    if not math.isfinite(scale) or scale <= 0 or not math.isfinite(scale * 3000):
        return []
    step = scale * 1000
    points = []
    # An integral number of samples per fringe retains every peak and zero.
    for i in range(-120, 121):
        u = i / 40
        phase = math.pi * u
        if double:
            intensity = math.cos(phase) ** 2
        else:
            intensity = (math.sin(phase) / phase) ** 2 if i else 1.0
        points.append([step * u, round(intensity, 8)])
    name = "Fringe spacing" if double else "First minima"
    mark = "" if double else "±"
    return [
        GraphBlockSpec(
            type="trajectory",
            variable="x",
            expr="I(x)/I₀",
            points=points,
            x_min=-3 * step,
            x_max=3 * step,
            x_label="x (mm)",
            y_label="I/I₀",
            title=f"{name} {mark}{given_number(step)} mm",
        )
    ]
