"""The forces on a body in a fluid: its weight down and the fluid's upthrust up.

"show the forces on the block" after a wooden block floating in water, and "draw the forces
on the balloon" after a helium balloon in air, got "I couldn't draw this diagram." (physics
round, 2026-12-17, T15 #4 and #13): the free-body pictures knew a body on a surface, on a
slope, hanging or in flight, never one held up by the fluid it is in.

The words say how the two forces compare: a body that floats is held still by them, the
upthrust as large as its weight; one that rises (a helium balloon, a net upward force) has
the larger upthrust; one that sinks the larger weight. A body the words also tie, hold,
push or pull is another picture (a rope's tension, a hand), and so is one they say nothing
of: no picture is better than a wrong one.
"""

from __future__ import annotations

import re

from app.modules.physics.force_rigs import listed
from app.modules.physics.schemas import SimulationBlockSpec, SimulationVector
from app.modules.physics.solvers.force_scenes import free_body_scene

# A body in a fluid, held up by it.
FLUID = re.compile(
    r"\b(?:floats?|floating|buoyan(?:t|cy)|upthrust|balloons?|submerged|immersed)\b",
    re.IGNORECASE,
)
_RISES = re.compile(
    r"\b(?:rises?|rising|ascends?|ascending|lifts?\s+off|floats?\s+(?:up|away|upwards?)"
    r"|net\s+upward|upward\s+net|accelerates?\s+upwards?)\b",
    re.IGNORECASE,
)
# A body that rises unless the words say otherwise: a helium or hot-air balloon.
_LIGHTER = re.compile(r"\b(?:helium|hot[\s-]air)\b", re.IGNORECASE)
# Said to be still: the forces balance, whatever the body ("a helium balloon floats at rest",
# review of #3120).
_BALANCED = re.compile(
    r"\b(?:at\s+rest|stationary|motionless|hover(?:s|ing)?|(?:in\s+)?equilibrium|steady"
    r"|constant\s+(?:velocity|speed))\b",
    re.IGNORECASE,
)
_SINKS = re.compile(r"\b(?:sinks?|sinking|sank|net\s+downward)\b", re.IGNORECASE)
_FLOATS = re.compile(r"\b(?:floats?|floating)\b", re.IGNORECASE)
# Another force on it: a rope or a hand, or a push or a pull.
_OTHER_FORCE = re.compile(
    r"\b(?:rope|string|cable|cord|chain|tether(?:ed)?|anchor(?:ed)?|tied|held|holds?|pushe?[sd]?"
    r"|pull(?:s|ed)?|spring|scale|balance)\b",
    re.IGNORECASE,
)
UPTHRUST = "upthrust"


def floating_picture(text: str) -> tuple[SimulationBlockSpec, str] | None:
    """The body's weight and the fluid's upthrust, sized as the words compare them; None when
    they say nothing of how they compare, or name another force on it."""
    if _OTHER_FORCE.search(text) is not None:
        return None
    rises, sinks = _RISES.search(text) is not None, _SINKS.search(text) is not None
    if rises and sinks:
        return None
    if _BALANCED.search(text) is not None:
        if rises or sinks:
            return None  # still and moving at once: the words disagree
    elif not (rises or sinks):
        if _FLOATS.search(text) is None and _LIGHTER.search(text) is None:
            return None
        rises = _FLOATS.search(text) is None
    up = 1.6 if rises else 0.6 if sinks else 1.0
    vectors = [
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=up, label=UPTHRUST, body=0),
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label="mg", body=0),
    ]
    compared = (
        "larger than its weight" if rises else "smaller than its weight" if sinks else "equal to it"
    )
    forces = ["its weight mg down", f"the upthrust up, {compared}"]
    spec = free_body_scene(vectors, shape="box", alt="A body in a fluid: " + listed(forces) + ".")
    return spec[0], "a body in a fluid with " + listed(forces)
