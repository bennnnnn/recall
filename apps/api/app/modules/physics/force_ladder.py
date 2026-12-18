"""A ladder leaning against a wall, with the forces on it.

"a 6 m ladder of weight 150 N leans against a smooth wall at 60° to the ground. find the
friction force at the ground" then "show the forces" drew nothing (physics round, 2026-12-17,
T7 #8): the force pictures draw a box on a floor or a slope, and a ladder is neither. The
textbook's picture is the ladder as a rod from the ground to the wall: its weight W down at its
middle, the ground's normal force N₁ up and friction f toward the wall at its foot, and the
wall's normal force N₂ away from the wall at its top (and friction f₂ up the wall when the wall
is rough or a coefficient is stated at it). The angle is the one the question states to the
ground or to the wall, else θ. Someone or something on the ladder, a weight other than its
own, a ladder not uniform, a smooth floor, a wall whose friction is unclear, or the forces
asked on the wall or the floor is another picture: nothing is drawn (review of #3125).
"""

from __future__ import annotations

import math
import re

from app.modules.physics.force_rigs import ANGLE, RigPicture, listed
from app.modules.physics.givens import scan_givens
from app.modules.physics.scene_drawing.values import dimension_of
from app.modules.physics.schemas import (
    SimulationAngle,
    SimulationBlockSpec,
    SimulationSolid,
    SimulationVector,
)

_LADDER = re.compile(r"\bladders?\b", re.IGNORECASE)
_WALL = re.compile(r"\bwalls?\b", re.IGNORECASE)
# Someone or something on the ladder: its weight is a force this picture leaves out. "A
# ladder stands on rough ground" is the ladder standing; a person standing on it is named.
_ON_IT = re.compile(
    r"\b(?:man|woman|person|painter|worker|firefighter|boy|girl|child|climber|he|she|someone"
    r"|somebody)\b|\bclimb\w*|\bloads?\b|\bbuckets?\b|\bpaint\s+can\b|\bcrates?\b"
    r"|\bbox(?:es)?\b|\bblocks?\b|\bhang\w*|\bhung\b|\bsuspended\b|\bplaced\b|\brungs?\b",
    re.IGNORECASE,
)
# A ladder whose weight is not at its middle: the picture puts W there.
_NOT_UNIFORM = re.compile(
    r"\bnon-?\s?uniform\b|\bcent(?:re|er)\s+of\s+(?:gravity|mass)\b", re.IGNORECASE
)
# The forces asked on something other than the ladder: "the forces on the wall".
_ON_ANOTHER = re.compile(
    r"\bforces?\s+(?:acting\s+|exerted\s+)?(?:on|upon)\s+(?:the\s+)?(?:wall|floor|ground)\b",
    re.IGNORECASE,
)
# A floor with no friction: the ladder slides, no equilibrium to draw.
_SMOOTH_FLOOR = re.compile(
    r"\b(?:smooth|frictionless|icy)\s+(?:floor|ground)\b"
    r"|\b(?:floor|ground)\s+is\s+(?:smooth|frictionless)\b",
    re.IGNORECASE,
)
# The wall's friction, as the question says it: a rough wall or a coefficient at it, a
# smooth wall or one whose friction is denied (review of #3125: "There is no friction between
# the ladder and the wall" drew friction up the wall).
_ROUGH_WALL = re.compile(r"\brough\s+wall\b|\bwall\s+is\s+rough\b", re.IGNORECASE)
_SMOOTH_WALL = re.compile(
    r"\b(?:smooth|frictionless)\s+(?:vertical\s+)?wall\b|\bwall\s+is\s+(?:smooth|frictionless)\b",
    re.IGNORECASE,
)
_CLAUSE = re.compile(r"[^.?!;,]+")
_FRICTION = re.compile(r"\bfriction\w*|\bcoefficient\b|\u03bc|\bmu\b", re.IGNORECASE)
_DENIED = re.compile(
    r"\bno\b|\bneglect\w*|\bignor\w*|\bnegligible\b|\bwithout\b|\bzero\b|\bfrictionless\b",
    re.IGNORECASE,
)
_GIVEN_COEFFICIENT = re.compile(r"\b(?:coefficient|\u03bc|mu)\b[^.?!;,]*?\d", re.IGNORECASE)
_GROUND = re.compile(r"\b(?:ground|floor)\b", re.IGNORECASE)
# What a stated angle is measured from: the first of the ground's or the wall's words after it.
_FROM_WHAT = re.compile(
    r"^[^.?!]{0,30}?\b(?:(?P<ground>ground|floor|horizontal)|(?P<wall>wall|vertical))\b",
    re.IGNORECASE,
)
# A ladder's own weight or mass, by the words before its value ("a ladder of weight 150 N",
# "the ladder's mass is 20 kg") or after it ("a 20 kg ladder").
_OWN_BEFORE = re.compile(
    r"(?:\bladder(?:'s)?\s+(?:\w+\s+){0,2}?(?:weigh\w*|weight|mass)"
    r"|\b(?:weight|mass)\s+of\s+(?:the\s+)?(?:\w+\s+)?ladder)\s*(?:is\s+|of\s+|=\s*|:\s*)?$",
    re.IGNORECASE,
)
_OWN_AFTER = re.compile(
    r"\A\s*(?:[a-zA-Z]{1,3}\s+)?(?:,\s*)?(?:(?:\d+(?:\.\d+)?\s*[a-z]{1,2}|uniform|light|heavy"
    r"|long|wooden|metal|aluminium|aluminum)\s+){0,3}ladder\b",
    re.IGNORECASE,
)
_MASS = dimension_of("kg")
_FORCE = dimension_of("N")
_LENGTH = 4.0
_SHOWN_ANGLE = 60.0


def ladder_picture(text: str) -> RigPicture | None:
    """The ladder against the wall and the forces on it, or None when the words set no
    ladder against a wall, or another picture: someone or something on it, a weight other
    than its own, one not at its middle, a smooth floor, a wall whose friction is unclear, or
    the forces asked on the wall or the floor."""
    if _LADDER.search(text) is None or _WALL.search(text) is None:
        return None
    if any(
        pattern.search(text) is not None
        for pattern in (_ON_IT, _NOT_UNIFORM, _ON_ANOTHER, _SMOOTH_FLOOR)
    ):
        return None
    rough_wall = _rough_wall(text)
    if rough_wall is None or not _weights_are_its_own(text):
        return None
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


def _rough_wall(text: str) -> bool | None:
    """Whether the wall has friction: a rough wall or a coefficient stated at it; not when
    it is smooth, its friction denied, or never said; None when its words disagree, or
    friction at the wall is named but neither given nor denied ("find the friction at the
    wall")."""
    rough = _ROUGH_WALL.search(text) is not None
    smooth = _SMOOTH_WALL.search(text) is not None
    unclear = False
    for clause in _CLAUSE.findall(text):
        if _WALL.search(clause) is None or _FRICTION.search(clause) is None:
            continue
        if _DENIED.search(clause):
            smooth = True
        elif _GIVEN_COEFFICIENT.search(clause) and _GROUND.search(clause) is None:
            rough = True
        elif _GROUND.search(clause) is None:
            unclear = True
    if rough and smooth:
        return None
    return rough if rough or smooth or not unclear else None


def _weights_are_its_own(text: str) -> bool:
    """Every mass or force the question states is the ladder's own weight: another (a 10 kg
    mass hung from its top rung, a stated push) is a force the picture leaves out."""
    for given in scan_givens(text):
        if given.dimension not in (_MASS, _FORCE):
            continue
        if _OWN_BEFORE.search(text, 0, given.start) is None and not _OWN_AFTER.match(
            text[given.end :]
        ):
            return False
    return True


def _ground_angle(text: str) -> float | None:
    """The ladder's angle to the ground: as stated to the ground, or 90° less one stated to
    the wall, by whichever the words name first after it; None when no angle is stated, or
    it does not say from what."""
    for match in ANGLE.finditer(text):
        deg = float(match[1])
        if not 0 < deg < 90:
            continue
        reference = _FROM_WHAT.match(text[match.end() :])
        if reference is not None:
            return deg if reference.group("ground") else 90.0 - deg
    return None
