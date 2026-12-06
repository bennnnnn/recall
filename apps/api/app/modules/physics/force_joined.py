"""Free-body diagrams of two blocks joined by a rope on a level floor, one of them pulled.

"Two blocks of 4 kg and 6 kg are tied by a light rope on a frictionless floor. A 50 N force
pulls the 6 kg block. ... Draw the free-body diagram of each block." got "I couldn't draw
this diagram" (STEM round, 2026-12-06): ``force_pictures`` draws one body, and the rigs of
``force_rigs`` hang theirs over a pulley. A textbook draws each block on its own: the back
block with its weight m₁g, the normal force N and the rope's tension T forward; the front
block with m₂g, N, the tension T backward and the pull F forward; friction f backward on
each on a rough floor. Arrows keep symbol labels; no value is drawn.
"""

from __future__ import annotations

import re

from app.modules.physics.force_rigs import SLOPE, listed
from app.modules.physics.schemas import SimulationBlockSpec, SimulationBody, SimulationVector

# Two bodies on the rope: "two blocks", "both crates", "a pair of boxes".
_PAIR = re.compile(
    r"\b(?:two|both|pair\s+of)\s+(?:blocks|boxes|crates|masses|carts|trolleys|sleds|bodies)\b",
    re.IGNORECASE,
)
_JOINED = re.compile(
    r"\b(?:tied|joined|connected|linked|attached)\b[^.?!\n]{0,40}?\b(?:by|with|to)\b"
    r"[^.?!\n]{0,30}?\b(?:rope|string|cord|cable|chain|thread)\b",
    re.IGNORECASE,
)
_FLOOR = re.compile(r"\b(?:floor|table|ground|horizontal\s+surface|level\s+surface)\b", re.I)
_PULLED = re.compile(
    r"\b(?:pull(?:s|ed|ing)?|tow(?:s|ed|ing)?|drag(?:s|ged|ging)?)\b", re.IGNORECASE
)
_PULLEY = re.compile(r"\bpulleys?\b", re.IGNORECASE)

_SIZE = 0.4


def joined_blocks(text: str, friction: bool) -> tuple[list[SimulationBlockSpec], str] | None:
    """Each block's free-body diagram, and what they show; None for any other situation."""
    joined = (
        _PAIR.search(text) is not None
        and _JOINED.search(text) is not None
        and _FLOOR.search(text) is not None
        and _PULLED.search(text) is not None
        and SLOPE.search(text) is None
        and _PULLEY.search(text) is None
    )
    if not joined:
        return None
    back = ["its weight m₁g and the normal force N", "the tension T in the rope, forward"]
    front = [
        "its weight m₂g and the normal force N",
        "the tension T backward",
        "the pull F forward",
    ]
    if friction:
        back.append("friction f backward")
        front.append("friction f backward")
    specs = [
        _block("m₁g", front=False, friction=friction, forces=back),
        _block("m₂g", front=True, friction=friction, forces=front),
    ]
    shows = (
        "two blocks joined by a rope on a floor, each in its own diagram: on the back block "
        + listed(back)
        + "; on the pulled front block "
        + listed(front)
    )
    return specs, shows


def _block(weight: str, *, front: bool, friction: bool, forces: list[str]) -> SimulationBlockSpec:
    """One block on the floor with its forces: the rope's tension toward the other block."""
    rope = -1.0 if front else 1.0
    vectors = [
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label=weight, body=0),
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=1.0, label="N", body=0),
        SimulationVector(anchor=[rope * _SIZE, 0.0], dx=rope, dy=0.0, label="T", body=0),
    ]
    if front:
        vectors.append(SimulationVector(anchor=[_SIZE, 0.0], dx=1.0, dy=0.0, label="F", body=0))
    if friction:
        vectors.append(
            SimulationVector(anchor=[-_SIZE, -_SIZE * 0.6], dx=-0.5, dy=0.0, label="f", body=0)
        )
    centre = [0.0, _SIZE]
    name = "front block, pulled" if front else "back block"
    return SimulationBlockSpec(
        type="free_body",
        title="Free-Body Diagram",
        title_key="free_body",
        bodies=[
            SimulationBody(
                path=[centre, centre],
                radius=_SIZE,
                role="secondary" if front else "primary",
                shape="box",
            )
        ],
        vectors=vectors,
        ground=True,
        x_min=-2.6,
        x_max=2.6,
        y_min=-0.5,
        y_max=2.2,
        alt=f"The {name}, joined to the other by a rope on a floor: " + listed(forces) + ".",
    )
