"""A ladder leaning against a wall, with the forces on it.

"a 6 m ladder of weight 150 N leans against a smooth wall at 60° to the ground. find the
friction force at the ground" then "show the forces" drew nothing (physics round, 2026-12-17,
T7 #8): the force pictures draw a box on a floor or a slope, and a ladder is neither. The
textbook's picture is the ladder as a rod from the ground to the wall: its weight W down at its
middle, the ground's normal force N₁ up and friction f toward the wall at its foot, and the
wall's normal force N₂ away from the wall at its top (and friction f₂ up the wall when the wall
is rough). The angle is the one the question states to the ground or to the wall, else θ.
Someone or something on the ladder, or a smooth floor, is another picture: nothing is drawn.
"""

from __future__ import annotations

import math
import re

from app.modules.physics.force_rigs import ANGLE, RigPicture, listed
from app.modules.physics.schemas import (
    SimulationAngle,
    SimulationBlockSpec,
    SimulationSolid,
    SimulationVector,
)

_LADDER = re.compile(r"\bladders?\b", re.IGNORECASE)
_WALL = re.compile(r"\bwalls?\b", re.IGNORECASE)
# Someone or something on the ladder: its weight is a force this picture leaves out.
_ON_IT = re.compile(
    r"\b(?:man|woman|person|painter|worker|firefighter|boy|girl|child|climber|he|she)\b"
    r"|\bclimb\w*|\bstands?\b|\bstanding\b|\bloads?\b|\bbuckets?\b|\bpaint\s+can\b",
    re.IGNORECASE,
)
# A floor with no friction: the ladder slides, no equilibrium to draw.
_SMOOTH_FLOOR = re.compile(
    r"\b(?:smooth|frictionless|icy)\s+(?:floor|ground)\b|\b(?:floor|ground)\s+is\s+(?:smooth|frictionless)\b",
    re.IGNORECASE,
)
_ROUGH_WALL = re.compile(
    r"\brough\s+wall\b|\bwall\s+is\s+rough\b|\bfriction\b[^.?!]{0,30}\bwall\b"
    r"|\bwall\b[^.?!]{0,30}\bfriction\b",
    re.IGNORECASE,
)
_SMOOTH_WALL = re.compile(r"\b(?:smooth|frictionless)\s+wall\b|\bwall\s+is\s+smooth\b", re.I)
# What a stated angle is measured from, just after it.
_TO_THE_GROUND = re.compile(r"^[^.?!]{0,30}?\b(?:ground|floor|horizontal)\b", re.IGNORECASE)
_TO_THE_WALL = re.compile(r"^[^.?!]{0,30}?\b(?:wall|vertical)\b", re.IGNORECASE)
_LENGTH = 4.0
_SHOWN_ANGLE = 60.0


def ladder_picture(text: str) -> RigPicture | None:
    """The ladder against the wall and the forces on it, or None when the words set no
    ladder against a wall, or another picture (someone on it, a smooth floor)."""
    if _LADDER.search(text) is None or _WALL.search(text) is None:
        return None
    if _ON_IT.search(text) is not None or _SMOOTH_FLOOR.search(text) is not None:
        return None
    rough_wall = _ROUGH_WALL.search(text) is not None and _SMOOTH_WALL.search(text) is None
    stated = _ground_angle(text)
    deg = stated if stated is not None else _SHOWN_ANGLE
    rad = math.radians(deg)
    foot = [-_LENGTH * math.cos(rad), 0.0]
    top = [0.0, _LENGTH * math.sin(rad)]
    middle = [foot[0] / 2, top[1] / 2]
    vectors = [
        SimulationVector(anchor=middle, dx=0.0, dy=-1.0, label="W"),
        SimulationVector(anchor=foot, dx=0.0, dy=1.0, label="N₁"),
        SimulationVector(anchor=foot, dx=0.7, dy=0.0, label="f"),
        SimulationVector(anchor=top, dx=-1.0, dy=0.0, label="N₂"),
    ]
    forces = [
        "its weight W down at its middle",
        "the ground's normal force N₁ up and friction f toward the wall at its foot",
        "the wall's normal force N₂ away from the wall at its top",
    ]
    if rough_wall:
        vectors.append(SimulationVector(anchor=top, dx=0.0, dy=0.7, label="f₂"))
        forces.append("friction f₂ up the wall at its top")
    shown = f"{deg:g}°" if stated is not None else "θ"
    spec = SimulationBlockSpec(
        type="free_body",
        title="Free-Body Diagram",
        title_key="free_body",
        bodies=[],
        beam=[foot[0], foot[1], top[0], top[1]],
        solids=[SimulationSolid(rect=[0.0, 0.0, 0.3, top[1] + 0.6])],
        angles=[SimulationAngle(vertex=foot, start_deg=0.0, end_deg=deg, label=shown)],
        vectors=vectors,
        ground=True,
        x_min=foot[0] - 1.0,
        x_max=1.2,
        y_min=-0.4,
        y_max=top[1] + 0.9,
        alt=f"A ladder leaning against a wall at {shown} to the ground: " + listed(forces) + ".",
    )
    return spec, f"a ladder against a wall at {shown} to the ground, with " + listed(forces)


def _ground_angle(text: str) -> float | None:
    """The ladder's angle to the ground: as stated to the ground, or 90° less one stated to
    the wall; None when no angle is stated, or it does not say from what."""
    for match in ANGLE.finditer(text):
        deg = float(match[1])
        if not 0 < deg < 90:
            continue
        after = text[match.end() :]
        if _TO_THE_GROUND.match(after):
            return deg
        if _TO_THE_WALL.match(after):
            return 90.0 - deg
    return None
