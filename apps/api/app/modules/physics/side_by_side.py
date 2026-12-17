"""Two bodies leaving one height together, read beside the one body a reader binds.

The fall and projectile readers bind one body: "a 1 kg ball and a 3 kg ball are dropped
together from 5 m" binds the drop, and "one is dropped and one is launched horizontally at
5 m/s" the level launch. Both bodies fall the same, which is the point of such a question, so
the picture shows both (``solvers.motion_scenes.vertical_scene``'s ``beside``). Read only when
the words say they leave together, and only for a drop (two stated masses) or a level launch
beside a body that is dropped.
"""

from __future__ import annotations

import re

from app.modules.physics.extractors.unit_patterns import MASS_UNITS, NUMBER
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.schemas.intent import SideBody

_TOGETHER = re.compile(
    r"\btogether\b|\bsimultaneously\b|\bat\s+the\s+same\s+(?:time|instant|moment)\b",
    re.IGNORECASE,
)
_DROPPED = re.compile(r"\b(?:dropped|released)\b", re.IGNORECASE)
# "One is dropped", "the other ball is released": a second body dropped beside the launch.
_ONE_DROPPED = re.compile(
    r"\b(?:one|the\s+other|another|the\s+(?:first|second))(?:\s+(?:ball|stone|body))?"
    r"\s+(?:is\s+)?(?:simply\s+|just\s+)?(?:dropped|released)\b",
    re.IGNORECASE,
)
_MASS = re.compile(rf"({NUMBER})\s*({MASS_UNITS})(?![A-Za-z0-9/^])", re.IGNORECASE)


def side_by_side(intent: PhysicsIntent, text: str) -> tuple[SideBody, ...]:
    """The two bodies ``text`` sends off together, or none."""
    if _TOGETHER.search(text) is None:
        return ()
    p = intent.physics_params or {}
    if p.get("h0", 0.0) <= 0:
        return ()
    if intent.kind == "kinematics" and p.get("v0", 0.0) == 0:
        dropped = _DROPPED.search(text)
        masses = _MASS.findall(text[: dropped.start()]) if dropped else []
        if len(masses) != 2:
            return ()
        return tuple(SideBody(label=f"{number} {unit}") for number, unit in masses)
    if intent.kind == "projectile" and p.get("angle") == 0 and _ONE_DROPPED.search(text):
        return (SideBody(), SideBody(launched=True))
    return ()
