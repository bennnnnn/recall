"""Teaching scenes using only bound SI inputs and the regular physics solvers."""

import math

from app.modules.physics.extractors.surface_gravity import (
    EARTH_G,
    detect_gravity,
    gravity_unit_unread,
    names_a_gravity,
    stated_gravity,
)
from app.modules.physics.force_mentions import air_resistance_stated
from app.modules.physics.scene_drawing.schematics.applied import solved_scene
from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.solvers.wave_scenes import standing_scene

LESSON_CONTRACT = """
* resolve: a single vector split along perpendicular axes, not a slope, work or
  resultant problem. One magnitude (force, velocity, acceleration or displacement)
  and one acute angle from the positive horizontal (above or below). Use only if
  horizontal orientation is positive or free. Never convert the reference axis.
* horizontal_launch: ideal horizontal departure from a height under uniform
  gravity, even when only the landing position or time is asked. height (drop),
  speed (initial), g (only if given). No drag, other forces or sloping ground.
* angled_launch: free projectile fired above the horizontal, landing at launch
  level or a stated height below it. speed, angle above horizontal, optional
  height (initial elevation), g only if given. No drag, bounce, wind or slope.
* string_mode: one standing wave on a string fixed at both ends. length, loops
  (number of half waves or harmonic number), optional frequency, ends (only if counted explicitly).
  Do not use a count of nodes or an overtone number as loops.
"""

_VECTORS = {
    "force": ("F", "N"),
    "velocity": ("v", "m/s"),
    "acceleration": ("a", "m/s²"),
    "displacement": ("d", "m"),
}
PROJECTIONS = tuple(
    {name: unit, side: "degree"}
    for name, (_, unit) in _VECTORS.items()
    for side in ("above", "below")
)


def resolve(data: dict[str, float]) -> SimulationBlockSpec | None:
    name = next(key for key in _VECTORS if key in data)
    symbol, unit = _VECTORS[name]
    angle = data["above"] if "above" in data else data["below"]
    if not 0 < angle < math.pi / 2 or data[name] <= 0:
        return None
    return solved_scene(
        PhysicsIntent(
            kind="force",
            physics_op="resolve_vector",
            physics_params={
                symbol: data[name],
                "angle": math.degrees(angle),
                "y_sign": -1.0 if "below" in data else 1.0,
            },
            physics_units={symbol: unit, "angle": "deg"},
        )
    )


def launch_gravity(text: str, supplied: float | None) -> float | None:
    if air_resistance_stated(text.lower()) or gravity_unit_unread(text):
        return None
    gravity = detect_gravity(text)
    if supplied is not None:
        return gravity if math.isclose(gravity, supplied) else None
    if gravity == EARTH_G and names_a_gravity(text) and stated_gravity(text) is None:
        return None
    return gravity


def angled_launch(data: dict[str, float]) -> SimulationBlockSpec | None:
    if not 0 < data["angle"] < math.pi / 2:
        return None
    return _launch(data, math.degrees(data["angle"]))


def horizontal_launch(data: dict[str, float]) -> SimulationBlockSpec | None:
    return _launch(data, 0.0)


def _launch(data: dict[str, float], angle: float) -> SimulationBlockSpec | None:
    height = data.get("height", 0.0)
    if height < 0 or (not height and not angle) or min(data["speed"], data["g"]) <= 0:
        return None
    return solved_scene(
        PhysicsIntent(
            kind="projectile",
            physics_op="range",
            physics_params={"v0": data["speed"], "h0": height, "angle": angle, "g": data["g"]},
            physics_units={"angle": "deg"},
        )
    )


def string_mode(data: dict[str, float]) -> SimulationBlockSpec | None:
    if min(data.values()) <= 0 or not data["loops"].is_integer() or data.get("ends", 2) != 2:
        return None
    return standing_scene(data["length"], int(data["loops"]), 2.0, pipe=False)
