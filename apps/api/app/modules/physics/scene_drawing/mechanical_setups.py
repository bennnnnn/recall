"""Physical scenes reconstructed only from fully accounted-for measurements."""

from __future__ import annotations

import math
import re

from app.modules.physics.display import plain_number
from app.modules.physics.force_mentions import force_set_aside
from app.modules.physics.page_sense import stated_turns
from app.modules.physics.request_context import with_request_context
from app.modules.physics.scene_drawing.guards import swings_from_unloaded_length
from app.modules.physics.scene_drawing.round_motion import permits_uniform_lap
from app.modules.physics.scene_drawing.setup import setup_readings
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec, SimulationBody, SimulationVector
from app.modules.physics.schemas.simulation import SimulationSolid
from app.modules.physics.solver import solve_physics
from app.modules.physics.solvers.circular import circle_scene
from app.modules.physics.solvers.si import params_in_si
from app.modules.physics.unread import unread_in_request
from app.services.solving import SolveServiceError

_OTHER = re.compile(
    r"\b(?:not|instead|except|another|then|initially|varying|variable|decelerat\w*|"
    r"accelerating|left|compressed|rolling|diameter|"
    r"height above|altitude|elliptic\w*|slows?|slowing|speeds up|slipping)\b",
    re.I,
)


# The solver's path starts from rest at one end of the swing. A mass already moving through
# the middle at the start has another phase.
_STARTS_MOVING = re.compile(
    r"\bmoving\s+(?:to\s+the\s+)?(?:right|up|down|towards?)\w*|\bat the start\b|\bt\s*=\s*0\b",
    re.I,
)
# A cube pushed under is no floating cube yet, and a hollow one's material is not its density.
_NOT_AT_REST_OR_SOLID = re.compile(
    r"\b(?:hollow|sealed|shell|push\w*|press(?:ed|es|ing)?|underwater|releas\w*|"
    r"(?:fully|completely|totally)\s+(?:submerged|immersed|under\w*))\b",
    re.I,
)
_LOSS = re.compile(r"\b(?:(?:air\s+)?(?:drag|resistance|friction)|damp\w*)\b")


def _other_effects(text: str) -> bool:
    lower = text.lower()
    return bool(_OTHER.search(lower)) or any(
        not force_set_aside(lower, mention) for mention in _LOSS.finditer(lower)
    )


def _release(scene: SimulationBlockSpec, text: str) -> SimulationBlockSpec | None:
    """The hanging solver starts below equilibrium. An upper release is half a cycle later."""
    if scene.type != "spring":
        return scene
    above = re.search(r"\b(?:above|upwards?|lifted|raised)\b", text, re.I)
    below = re.search(r"\b(?:below|downwards?)\b", text, re.I)
    if (above or below) and scene.ground:
        return None  # Released up or down: no mass sliding on a floor.
    if not above:
        return scene
    if below:
        return None
    body = scene.bodies[0]
    ys = [y for _, y in body.path]
    twice_rest = max(ys) + min(ys)
    path = [[x, twice_rest - y] for x, y in body.path]
    return scene.model_copy(update={"bodies": [body.model_copy(update={"path": path})]})


def solved_motion(stated: Stated) -> SimulationBlockSpec | None:
    """Prefer the solver's own samples when multiple asks describe one motion."""
    text = stated.text
    if _other_effects(text) or unread_in_request(text):
        return None
    values = {g.dimension: g.si for g in stated.left}
    if len(values) != len(stated.left):
        return None
    if re.search(r"\bspring\b", text, re.I):
        if _STARTS_MOVING.search(text) or swings_from_unloaded_length(text):
            return None
        allowed = {"shm_period", "spring_max_speed", "shm_frequency"}
        roles = {"m": "kg", "k": "N/m", "amplitude": "m"}
    elif re.search(r"\b(?:upward[s]?|straight up|vertically up)\b", text, re.I) and re.search(
        r"\b(?:ground|launch) level\b|\bfrom (?:the )?ground\b", text, re.I
    ):
        allowed = {"time_to_ground", "vertical_max_height", "time_to_peak"}
        roles = {"v0": "m/s", "g": "m/s²"}
    else:
        return None
    expected = {key: values.get(dimension_of(unit)) for key, unit in roles.items()}
    if len(values) != len(expected) or any(v is None or v <= 0 for v in expected.values()):
        return None
    scenes = []
    for reading in setup_readings(text):
        if reading.physics_op not in allowed:
            return None
        params = params_in_si(reading)
        # A frequency reading carries no amplitude. It can corroborate a
        # complete reading, but cannot supply the displacement on its own.
        if reading.physics_op == "shm_frequency" and params == {
            "m": expected["m"],
            "k": expected["k"],
        }:
            continue
        if params != expected:
            return None
        if reading.physics_op == "spring_max_speed":
            # Same complete physical setup. Only the period solver owns the path.
            reading = with_request_context(
                reading.model_copy(update={"physics_op": "shm_period"}), text
            )
        try:
            scenes.extend(solve_physics(reading).simulation_specs or [])
        except (SolveServiceError, ArithmeticError, ValueError):
            return None
    if not scenes or any(scene.bodies != scenes[0].bodies for scene in scenes):
        return None
    return _release(scenes[0], text)


# The drawn marker starts at the right of its circle; "starts at the top" is another path.
_STARTS_ELSEWHERE = re.compile(r"\b(?:top|bottom|highest|lowest)\b", re.I)


def uniform_rotation(stated: Stated) -> SimulationBlockSpec | None:
    """One fixed radius and either angular speed or a central gravitational parameter."""
    text = stated.text
    senses = stated_turns(text)
    if (
        len(stated.left) != 2
        or len(senses) > 1
        or not permits_uniform_lap(text)
        or _STARTS_ELSEWHERE.search(text)
        or _other_effects(text)
        or unread_in_request(text)
    ):
        return None
    lengths = [g for g in stated.left if g.dimension == dimension_of("m")]
    if len(lengths) != 1:
        return None
    length = lengths[0]
    if not re.search(r"\bradius\s*(?:(?:of|is|=)\s*)?$", text[: length.start], re.I):
        return None
    r = length.si
    if not r or not 1e-8 < r < 1e16:
        return None
    rate = next(g for g in stated.left if g != length)
    if rate.dimension == dimension_of("rad/s") and re.search(
        r"\b(?:wheel|rim|disc|disk|rotor)\b", text, re.I
    ):
        if (
            not rate.si
            or rate.si <= 0
            or not re.search(r"\b(?:rotat\w*|turns?|spins?|rpm)\b", text, re.I)
        ):
            return None
        # SI dimensions alone cannot distinguish cycles from radians.
        if rate.unit == "Hz":
            speed = r * math.tau * rate.si
        elif rate.unit in {"rad/s", "rpm"}:
            speed = r * rate.si
        else:
            return None
    elif (
        re.search(r"\bcircular orbit\b", text, re.I)
        and re.search(r"(?:\bGM|gravitational parameter|μ)\s*(?:=|of|is)?\s*$", text[: rate.start])
        and re.match(r"\s*m(?:³|\^?3)\s*/\s*s(?:²|\^?2)(?![\w^])", text[rate.end :])
        and rate.value > 0
    ):
        speed = math.sqrt(rate.value / r)
    else:
        return None
    inward = speed * speed / r
    if not math.isfinite(inward) or inward <= 0:
        return None
    radial = f"a = {plain_number(inward)} m/s²"
    if len(radial) > 24 or len(plain_number(speed)) > 16:
        return None
    return circle_scene(r, speed, "turns_clockwise" in senses, radial)


def floating_cube(stated: Stated) -> SimulationBlockSpec | None:
    """A freely floating upright cube displaces its own weight."""
    text = stated.text
    if len(stated.left) != 3 or not re.search(r"\bcube\b", text, re.I) or unread_in_request(text):
        return None
    afloat = re.search(r"\bfloat(?:s|ing)?\s+(?:freely\s+)?(?:on|in)\b", text, re.I)
    if (
        not afloat
        or _other_effects(text)
        or _NOT_AT_REST_OR_SOLID.search(text)
        or re.search(r"\b(?:held|load|attached|tilted|string|tether\w*)\b", text, re.I)
    ):
        return None
    densities = [g for g in stated.left if g.dimension == dimension_of("kg/m³")]
    sizes = [g for g in stated.left if g.dimension == dimension_of("m")]
    if (
        len(densities) != 2
        or len(sizes) != 1
        or not densities[0].start < afloat.start() < densities[1].start
    ):
        return None
    side = sizes[0]
    if not re.search(r"\b(?:side|edge)(?: length)?(?: of| is)?\s*$", text[: side.start], re.I):
        return None
    obj, fluid = (g.si for g in densities)
    if (
        not obj
        or not fluid
        or not 0 < obj < fluid
        or not math.isfinite(fluid)
        or not side.si
        or not 1e-8 < side.si < 1e6
    ):
        return None
    depth = obj / fluid
    top = 1 - depth
    centre = [0, 0.5 - depth]
    return SimulationBlockSpec(
        type="free_body",
        title=f"{plain_number(depth * 100)}% submerged",
        bodies=[SimulationBody(shape="box", radius=0.5, path=[centre, centre])],
        x_min=-1.6,
        x_max=1.6,
        y_min=-depth - 0.45,
        y_max=top + 0.45,
        solids=[SimulationSolid(rect=[-1.5, -depth - 0.35, 1.5, 0], kind="fluid")],
        vectors=[
            SimulationVector(
                anchor=[0.67, 0],
                dx=0,
                dy=top,
                role="measure",
                label=f"{plain_number(side.si * top)} m",
            )
        ],
        alt=f"A floating cube has {plain_number(top * 100)}% of its height above the liquid.",
    )
