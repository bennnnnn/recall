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
    r"\b(?:rises?|rising|rose|ascends?|ascending|lifts?\s+off|floats?\s+(?:up|away|upwards?)"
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
_SINKS = re.compile(
    r"\b(?:sinks?|sinking|sank|sunk|descends?|descending|descended|falls?|falling|fell"
    r"|drops?|dropping|net\s+downward|accelerates?\s+downwards?)\b",
    re.IGNORECASE,
)
_FLOATS = re.compile(r"\b(?:floats?|floating|floated)\b", re.IGNORECASE)
# A clause that does not state what the body does: a question, a condition, a negation, an
# excess ("too dense to float"), a prediction ("will it float?", "determine whether it
# floats"). A state word in one is no state: the picture is not drawn (review of #3120,
# round 2: "too dense to float", "determine whether the block floats" and "does not sink; it
# floats" were drawn floating or sinking).
_NOT_STATED = re.compile(
    r"\b(?:if|whether|unless|would|will|could|can|cannot|might|should|does|do|did|is\s+it"
    r"|determine|decide|predict|explain|show\s+that|too|enough|not|never|no|nor|neither"
    r"|without|instead|until)\b|n't\b",
    re.IGNORECASE,
)
_CLAUSES = re.compile(r"[^.?!;]+[.?!;]?")
# Asked about, not stated: "what is the net upward force?" names the force the question asks.
_ASKED_FORCE = re.compile(r"\bnet\s+(?:upward|downward)\s+force\b", re.IGNORECASE)
# Another force on it: a rope or a hand, or a push or a pull.
_OTHER_FORCE = re.compile(
    r"\b(?:rope|string|cable|cord|chain|tether(?:ed)?|anchor(?:ed)?|tied|held|holds?|pushe?[sd]?"
    r"|pull(?:s|ed)?|spring|scale|balance)\b",
    re.IGNORECASE,
)
UPTHRUST = "upthrust"


def _states(text: str) -> set[str] | None:
    """What the words state the body does, clause by clause: "rises", "sinks", "floats" or
    "still"; None when a state word sits in a clause that does not state it."""
    states: set[str] = set()
    for clause in _CLAUSES.findall(text):
        said = _ASKED_FORCE.sub(" ", clause) if clause.rstrip().endswith("?") else clause
        found = {
            state
            for state, words in (
                ("rises", _RISES),
                ("sinks", _SINKS),
                ("floats", _FLOATS),
                ("still", _BALANCED),
            )
            if words.search(said) is not None
        }
        if not found:
            continue
        if said.rstrip().endswith("?") or _NOT_STATED.search(said) is not None:
            return None
        states |= found
    return states


def floating_picture(text: str) -> tuple[SimulationBlockSpec, str] | None:
    """The body's weight and the fluid's upthrust, sized as the words compare them; None when
    they say nothing of how they compare, say it in a question, a condition or a negation,
    disagree, or name another force on it."""
    if _OTHER_FORCE.search(text) is not None:
        return None
    states = _states(text)
    if states is None:
        return None
    # "floats" and "still" both balance; "floats up" is a rise, read by _RISES alone.
    moving = states & {"rises", "sinks"}
    if len(moving) > 1 or (moving and "still" in states):
        return None
    if "floats" in states and moving and "rises" not in moving:
        return None
    if not states:
        if _LIGHTER.search(text) is None:
            return None
        moving = {"rises"}
    rises, sinks = "rises" in moving, "sinks" in moving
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
