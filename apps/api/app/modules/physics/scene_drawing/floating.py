"""The forces on a floating body: its weight down and the water's upthrust up, equal.

"can you draw the forces on the floating ship" after "Why does a steel ship float when a
steel bolt sinks?" got "I couldn't draw this diagram" (STEM round, 2026-12-03): the
simplest free-body diagram there is, which no situation of ``force_pictures`` reads. The
figure read names it ({"kind": "forces", "body": "ship", "forces": ["weight",
"upthrust"]}) and the server draws it only when the words say the body floats and those
two are every force named: a body held under water by a string, or sinking, is another
picture.
"""

from __future__ import annotations

import re

from app.modules.physics.schemas import SimulationBlockSpec, SimulationSolid, SimulationVector
from app.modules.physics.solvers.force_scenes import free_body_scene

_FLOAT = r"(?:float(?:s|ing|ed)?|afloat)"
# A body the water does not hold up alone: tied down, pushed or held under, speeding up,
# or carrying a load ("a man stands in it", "a coin resting on top"; review of #2782).
_HELD = re.compile(
    r"\b(?:string|rope|cable|chain|tied|anchored|moored|towed|pulled|push(?:es|ed|ing)?|"
    r"held\s+(?:down|under)|accelerat\w*|stands?|standing|sits?|sitting|rest(?:s|ing)?\s+on|"
    r"placed\s+on|on\s+top|loads?|loaded|cargo|passengers?|carr(?:y|ies|ying)|"
    r"weighs?\s+down)\b",
    re.IGNORECASE,
)
# A body in air, not water: a balloon's upthrust is the air's (review of #2782).
_IN_AIR = re.compile(r"\b(?:air|balloons?|helium|airships?|blimps?)\b", re.IGNORECASE)
# Words that say it does not float: "it sinks", "does not float", "why doesn't a block float".
_SINKS = re.compile(
    r"\bit\s+(?:sinks|sank)\b|(?:\bnot|n't|\bnever|\bcannot)\s+(?:\w+\s+){0,4}?(?:be\s+)?float\w*",
    re.IGNORECASE,
)
FLOATING_FORCES = frozenset({"weight", "upthrust"})


def _floats(question: str, body: str) -> bool:
    """The words say this body floats: "the floating ship", "a steel ship floats" (a bolt
    that sinks beside it is another body)."""
    name = rf"{re.escape(body.strip().lower())}(?:e?s)?"
    # "the floating ship", or the body then its own verb; never "a cork floats but a stone".
    near = rf"\bfloating\s+(?:\w+\s+)?{name}\b|\b{name}\b(?:\W+\w+){{0,3}}?\W+{_FLOAT}\b"
    # A sink word said of it, never one it is said not to do: "float and not sink",
    # "float without sinking" (review of #2782).
    sinks = (
        rf"\b{name}\b(?:\W+\w+){{0,3}}?\W+(?<!\bnot\s)(?<!\bnever\s)(?<!\bwithout\s)"
        r"(?:sinks?|sank|sinking)\b"
    )
    if _SINKS.search(question) or re.search(sinks, question, re.IGNORECASE):
        return False  # "Does the steel bolt float? No, it sinks."
    return re.search(near, question, re.IGNORECASE) is not None


def floating_picture(question: str, body: str) -> SimulationBlockSpec | None:
    """The floating body's free-body diagram, the water's surface through it; None unless
    the words say this body floats and nothing else holds it."""
    if not _floats(question, body) or _HELD.search(question) or _IN_AIR.search(question):
        return None
    vectors = [
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=1.0, label="U", body=0),
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label="mg", body=0),
    ]
    alt = (
        "A floating body: its weight mg down and the upthrust U of the water up, equal in "
        "size, so it floats at rest."
    )
    (spec,) = free_body_scene(
        vectors,
        shape="box",
        title_key="buoyancy",
        # The water it floats in, its surface through the body: the upthrust is its push.
        solids=[SimulationSolid(rect=[-1.9, -1.95, 1.9, 0.0], kind="fluid")],
        alt=alt,
    )
    return spec
