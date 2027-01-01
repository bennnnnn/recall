"""Planar circular paths from one complete, independently read physical setup."""

from __future__ import annotations

import math
import re

from app.modules.physics.display import given_number, plain_number
from app.modules.physics.extractors.cues import FROM_REST_RE
from app.modules.physics.motion import read_motion
from app.modules.physics.page_sense import stated_turns
from app.modules.physics.scene_drawing.setup import fall_window_seconds, setup_readings
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec, SimulationBody, SimulationTether
from app.modules.physics.schemas.simulation import ARROW_LABEL_MAX, MAX_PATH_POINTS
from app.modules.physics.solvers.circular import circle_scene
from app.modules.physics.solvers.si import params_in_si

_CIRCLE = {"centripetal_acceleration", "centripetal_force", "orbital_period", "angular_velocity"}
_SPIN = {"rotational_omega", "rotational_theta"}


def round_motion(stated: Stated) -> SimulationBlockSpec | None:
    """Require the solver's interpretation and a matching role for every given."""
    text = stated.text
    senses = stated_turns(text)
    if len(senses) > 1:
        return None
    clockwise = "turns_clockwise" in senses
    readings = setup_readings(text)
    if not readings:
        return None
    inputs: dict[str, float] = {}
    for reading in readings:
        for name, value in params_in_si(reading).items():
            if inputs.setdefault(name, value) != value:
                return None
    ops = {reading.physics_op for reading in readings}
    window = fall_window_seconds(text)
    if ops <= _CIRCLE:
        # A lap is the whole circle: an asked first second of it is another picture.
        # "Find the centripetal acceleration and force" reads as its first ask alone.
        force = ops != {"centripetal_acceleration"} or "force" in text.lower()
        return _uniform(stated, inputs, clockwise, force=force) if window is None else None
    if ops <= _SPIN and window in (None, inputs.get("t")):
        return _spin(stated, inputs, clockwise)
    return None


def permits_uniform_lap(text: str) -> bool:
    """Radial acceleration changes the heading, not the speed along the path."""
    # An unqualified acceleration in the ask may be the inward acceleration.
    # Angular and tangential acceleration, or a verb stating a speed change,
    # still rule out one constant-speed revolution.
    if re.search(r"\b(?:angular|tangential)\s+acceleration\b", text, re.I):
        return False
    along = re.sub(r"\bacceleration\b", "", text, flags=re.I)
    motion = read_motion(along)
    return not (motion.changes_speed or motion.turns_round) and not re.search(
        r"\b(?:vertical|banked|diameter|chang(?:e[sd]?|ing)|slowing|instantaneous|initially|"
        r"variable|var(?:y|ies|ying)|non[- ]?uniform|increas\w*|decreas\w*)\b",
        along,
        re.I,
    )


def _uniform(
    stated: Stated, p: dict[str, float], clockwise: bool, *, force: bool
) -> SimulationBlockSpec | None:
    """The inward arrow is the force when a mass gives it, unless only the acceleration is
    asked (``force``)."""
    # A vertical loop or a speed at an instant does not determine a whole lap.
    if not re.search(r"\b(?:circle|circular)\b", stated.text, re.I) or not permits_uniform_lap(
        stated.text
    ):
        return None
    if not {"r", "v"} <= p.keys() <= {"r", "v", "m"}:
        return None
    values = {g.dimension: g.si for g in stated.left}
    r, v = p["r"], p["v"]
    if values.pop(dimension_of("m"), None) != r or values.pop(dimension_of("m/s"), None) != v:
        return None
    mass = values.pop(dimension_of("kg"), None)
    if values or p.get("m", mass) != mass or r <= 0 or v <= 0:
        return None
    inward = v * v / r
    force = force and mass is not None
    if force and mass is not None:
        inward *= mass
    if not math.isfinite(inward) or inward <= 0 or not math.isfinite(r * 1.35):
        return None
    radial = f"F = {plain_number(inward)} N" if force else f"a = {plain_number(inward)} m/s²"
    if len(radial) > ARROW_LABEL_MAX:
        return None
    return circle_scene(r, v, clockwise, radial)


def _spin(stated: Stated, p: dict[str, float], clockwise: bool) -> SimulationBlockSpec | None:
    # A marker on a unit rim shows angles without inventing a physical radius.
    if set(p) != {"omega0", "ang_alpha", "t"} or re.search(
        r"\b(?:variable|varying|changing|non[- ]?constant|decelerat\w*|slowing|rolling)\b",
        stated.text,
        re.I,
    ):
        return None
    start, alpha, duration = p["omega0"], p["ang_alpha"], p["t"]
    expected = {dimension_of("rad/s²"): alpha, dimension_of("s"): duration}
    if start:
        expected[dimension_of("rad/s")] = start
    elif not FROM_REST_RE.search(stated.text):
        return None
    if {g.dimension: g.si for g in stated.left} != expected:
        return None
    end = start + alpha * duration
    # Keep even the fastest step below a sixteenth of a turn. Never alias a
    # fast rotation into a wheel apparently going backwards.
    travel = end * duration
    if not math.isfinite(travel) or not 0 < travel <= (MAX_PATH_POINTS - 1) * math.tau / 16:
        return None
    intervals = max(95, math.ceil(16 * travel / math.tau))
    path = []
    for i in range(intervals + 1):
        t = duration * (i / intervals)
        angle = (start + alpha * t / 2) * t
        path.append([math.cos(angle), (-1 if clockwise else 1) * math.sin(angle)])
    label = f"\u03b1 = {given_number(alpha)} rad/s²"
    return SimulationBlockSpec(
        type="orbit",
        title=f"Rotation over {given_number(duration)} s",
        bodies=[SimulationBody(path=path, radius=0.065, label=label)],
        centre=[0, 0],
        tethers=[SimulationTether(anchor=[0, 0], body=0)],
        x_min=-1.4,
        x_max=1.4,
        y_min=-1.4,
        y_max=1.4,
        alt=f"A point on the rim rotates through {plain_number((start + end) * duration / 2)} rad "
        f"in {given_number(duration)} s, ending at {plain_number(end)} rad/s.",
    )
