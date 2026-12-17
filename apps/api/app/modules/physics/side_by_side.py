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
from collections.abc import Callable

from app.modules.physics.display import GIVEN_FIGURES, plain_number
from app.modules.physics.givens import scan_givens
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.schemas.intent import SideBody

# Leaving together, never joined together: "two blocks glued together are dropped" is one body.
_TOGETHER = re.compile(
    r"(?<!glued\s)(?<!tied\s)(?<!stuck\s)(?<!joined\s)(?<!fixed\s)(?<!bolted\s)"
    r"(?<!fastened\s)(?<!attached\s)(?<!strapped\s)(?<!taped\s)(?<!welded\s)(?<!locked\s)"
    r"(?<!connected\s)(?<!clamped\s)\btogether\b"
    r"|\bsimultaneously\b|\bat\s+the\s+same\s+(?:time|instant|moment)\b",
    re.IGNORECASE,
)
_LABEL_LENGTH = 24
_DROPPED = re.compile(r"\b(?:dropped|released)\b", re.IGNORECASE)
# "One is dropped", "the other ball is released": a second body dropped beside the launch.
_ONE_DROPPED = re.compile(
    r"\b(?:one|the\s+other|another|the\s+(?:first|second))(?:\s+(?:ball|stone|body))?"
    r"\s+(?:is\s+)?(?:simply\s+|just\s+)?(?:dropped|released)\b",
    re.IGNORECASE,
)


def side_by_side(
    intent: PhysicsIntent, text: str, folded: Callable[[], str]
) -> tuple[SideBody, ...]:
    """The two bodies ``text`` sends off together, or none. ``folded`` gives the question as the
    physics readers fold it (the caller's, so this module stays below the extractor)."""
    if _TOGETHER.search(text) is None:
        return ()
    p = intent.physics_params or {}
    if p.get("h0", 0.0) <= 0:
        return ()
    if intent.kind == "kinematics" and p.get("v0", 0.0) == 0:
        masses = _masses(folded())
        if len(masses) != 2:
            return ()
        return tuple(
            SideBody(label=label if len(label) <= _LABEL_LENGTH else None) for label in masses
        )
    if intent.kind == "projectile" and p.get("angle") == 0 and _ONE_DROPPED.search(text):
        return (SideBody(), SideBody(launched=True))
    return ()


def _masses(folded: str) -> list[str]:
    """The masses stated before the drop in ``folded``, the question as the readers fold it
    ("1.5 x 10^3 kg" is 1500 kg), each written at its stated figures."""
    dropped = _DROPPED.search(folded)
    if dropped is None:
        return []
    return [
        f"{plain_number(given.value, GIVEN_FIGURES)} {given.unit}"
        for given in scan_givens(folded[: dropped.start()])
        if given.dimension == "[mass]^1"
    ]
