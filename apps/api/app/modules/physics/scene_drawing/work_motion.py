"""A checked force on one body and the displacement its work spans."""

from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING

from app.modules.physics.display import GIVEN_FIGURES, plain_number
from app.modules.physics.extractors.cues import says_no_friction
from app.modules.physics.extractors.surface_gravity import detect_gravity
from app.modules.physics.net_force import others_share_the_force
from app.modules.physics.scene_drawing.setup import setup_readings
from app.modules.physics.scene_drawing.values import Stated, dimension_of, starts_from_rest
from app.modules.physics.schemas import SimulationBlockSpec, SimulationVector
from app.modules.physics.solvers.line_scenes import SEES_MOTION, LineBody, line_scene
from app.modules.physics.solvers.si import params_in_si
from app.services.solving import SolveServiceError

if TYPE_CHECKING:
    from app.modules.physics.scene_drawing.vector_layout import Arrow

# The angle to a displacement alone says nothing about the orientation of the track.
_LEVEL = re.compile(
    r"\b(?:level|horizontal|flat)[ ,]+(?:(?:smooth|frictionless)\s+)?"
    r"(?:track|surface|plane|ground|table|floor|road)\b|\b(?:floor|table)\b",
    re.I,
)
# A force that changes, or only its average, gives the work and never one acceleration.
_CHANGING = re.compile(r"\b(?:var(?:y|ies|ied|ying|iable)|averag\w*|mean|chang(?:es|ing))\b", re.I)


def _run(question: str, force: Arrow) -> tuple[float, float] | None:
    """A unique displacement and acceleration, with no other unresolved givens."""
    if (
        not SEES_MOTION.search(question)
        or not force.mass
        or not force.mass.si
        or force.compass
        or not starts_from_rest(question)
        or not _LEVEL.search(question)
        or not says_no_friction(question)
        or _CHANGING.search(question)
        or others_share_the_force(question.lower())
    ):
        return None
    mass = force.mass.si
    ux, uy = force.unit
    if mass <= 0 or force.si <= 0 or ux <= 0 or force.si * uy >= mass * detect_gravity(question):
        return None  # no forward travel from rest, or the body lifts off the surface
    stated = Stated.of(question)
    stated.take_gravity()
    remaining = [
        g
        for g in stated.left
        if g.start not in (force.given.start, force.mass.start) and g.dimension != dimension_of("°")
    ]
    if len(remaining) != 1 or remaining[0].dimension != dimension_of("m"):
        return None
    distance = remaining[0].si
    if distance is None or distance <= 0:
        return None
    # Require the solver to assign this very length to displacement. A rope
    # length, a height, or a distance belonging to a second part will not do.
    laws = [r for r in setup_readings(question) if r.physics_op in {"work", "work_energy_speed"}]
    if not laws:
        return None
    for reading in laws:
        p = params_in_si(reading)
        if (
            not math.isclose(p.get("F", 0), force.si)
            or not math.isclose(p.get("d", 0), distance)
            or not math.isclose(p.get("m", mass), mass)
            or not math.isclose(math.cos(p.get("angle", 0)), ux, abs_tol=1e-8)
        ):
            return None
    return distance, force.si * ux / mass


def work_motion(question: str, force: Arrow) -> SimulationBlockSpec | None:
    """A force riding on a sampled track. Otherwise retain the checked static arrows."""
    try:
        run = _run(question, force)
        if run is None:
            return None
        distance, acceleration = run
        duration = math.sqrt(2 * distance / acceleration)
        ux, uy = force.unit
        label = force.label
        if uy:
            label += f" ∠{plain_number(math.degrees(math.atan2(uy, ux)), GIVEN_FIGURES)}°"
        alt = (
            f"A {force.mass_label} body travels {plain_number(distance)} m from rest. "
            f"Applied force {label}."
        )
        scene = line_scene([LineBody(0, acceleration, label=force.mass_label)], duration, alt=alt)
        if scene is None or len(label) > 24:
            return None
        body = scene.bodies[0]
        gap = body.radius * 1.5
        vector = SimulationVector(
            anchor=[ux * gap, uy * gap],
            dx=ux * force.si,
            dy=uy * force.si,
            label=label,
            role="force",
            body=0,
        )
        body.shape = "box"
        scene.vectors = [v for v in scene.vectors if v.role == "measure"] + [vector]
        scene.arrows = []
        scene.arrow_labels = {}
        scene.x_max += distance * 0.38
        scene.y_max += distance * 0.22
        return scene
    except (SolveServiceError, ArithmeticError, ValueError):
        return None
