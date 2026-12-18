"""A ladder leaning against a wall, with the forces on it.

"a 6 m ladder of weight 150 N leans against a smooth wall at 60° to the ground. find the
friction force at the ground" then "show the forces" drew nothing (physics round, 2026-12-17,
T7 #8): the force pictures draw a box on a floor or a slope, and a ladder is neither. The
textbook's picture is the ladder as a rod from the ground to the wall: its weight W down at its
middle, the ground's normal force N₁ up and friction f toward the wall at its foot, and the
wall's normal force N₂ away from the wall at its top (and friction f₂ up the wall when the wall
is rough or a coefficient is stated at it). The angle is the one the question states to the
ground or to the wall, its reference written beside it, else θ.

It draws only a setup it accounts for whole (review of #3125): the forces asked on the ladder
(``force_pictures``), the ladder set against the wall in the words, and every statement of
friction placed at the surface its words name. Anything else on the ladder or acting on it
(someone, a load, a rope, a push), a weight not its own or not at its middle, a floor with no
friction, or friction it cannot place draws nothing.
"""

from __future__ import annotations

import math
import re

from app.modules.physics.force_rigs import ANGLE, RigPicture, listed
from app.modules.physics.givens import scan_givens
from app.modules.physics.scene_drawing.values import (
    dimension_of,
    own_weight_after,
    own_weight_before,
)
from app.modules.physics.schemas import (
    SimulationAngle,
    SimulationBlockSpec,
    SimulationSolid,
    SimulationVector,
)

LADDER = re.compile(r"\bladders?\b", re.IGNORECASE)
# The ladder set against the wall in one sentence ("a ladder leans against a smooth wall", "a
# ladder is placed with its top against a wall"): "special forces breach a wall with a
# ladder" sets none (review of #3125).
_SETS = re.compile(
    r"\b(?:lean(?:s|ed|ing)?|rest(?:s|ed|ing)?|stand(?:s|ing)?|stood|propped|placed|set"
    r"|inclined|positioned)\b",
    re.IGNORECASE,
)
_WALL = re.compile(r"\bwalls?\b", re.IGNORECASE)
# Anything else acting on the ladder, whose force this picture leaves out: someone on it
# (named, or standing, sitting or climbing on it), a load, a rope or tie, a push or a pull.
# "A ladder stands on rough ground" is the ladder standing.
_ON_IT = re.compile(
    r"\b(?:man|men|woman|women|person|people|student|pupil|painter|worker|firefighter|boy"
    r"|girl|child|climber|anyone|anybody|someone|somebody|he|she)\b|\bclimb\w*"
    r"|\b(?:stand|stood|sit|sat|kneel|knelt|perch|walk|put|hang|hung|is|are|was|were)\w*"
    r"\s+(?:\w+\s+){0,3}?(?:on|onto|up)\s+(?:it|the\s+ladder|this\s+ladder"
    r"|(?:the|its|a)\s+(?:\w+\s+)?(?:rung|step))\b"
    r"|\bloads?\b|\bbuckets?\b|\bpaint\s+can\b|\bcrates?\b|\bbox(?:es)?\b|\bblocks?\b"
    r"|\bhang\w*|\bhung\b|\bsuspended\b|\brungs?\b"
    r"|\b(?:ropes?|strings?|cables?|chains?|cords?|wires?|ties|tied|attached|fastened)\b"
    r"|\b(?:push|pull)\w*|\bappli(?:ed|es)\b|\b(?:horizontal|vertical)\s+force\b",
    re.IGNORECASE,
)
# A ladder whose weight is not at its middle: the picture puts W there.
_NOT_UNIFORM = re.compile(
    r"\bnon-?\s?uniform\b|\bcent(?:re|er)\s+of\s+(?:gravity|mass)\b"
    r"|\b(?:weight|gravity)\s+acts?\s+(?:at|through)\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?:[^.?!;]|\.\d)+")
_CLAUSE = re.compile(r"(?:[^.?!;,]|[.,]\d)+")
_FRICTION = re.compile(r"\bfriction\w*|\bcoefficients?\b|\u03bc|\bmu\b", re.IGNORECASE)
_DENIED = re.compile(
    r"\bno\b|\bneglect\w*|\bignor\w*|\bnegligible\b|\bwithout\b|\bzero\b|\bfrictionless\b",
    re.IGNORECASE,
)
# Values given in an order the words keep elsewhere: which is which is the reader's guess.
_RESPECTIVELY = re.compile(r"\brespectively\b", re.IGNORECASE)
_SURFACE = r"(?:(?P<wall>walls?)|(?P<ground>ground|floor))\b"
_SURFACES = re.compile(rf"\b{_SURFACE}", re.IGNORECASE)
# A surface's own adjective: "a smooth horizontal floor", "a rough, vertical wall", "rough
# ground and a smooth wall"; or "the wall is smooth".
_ADJECTIVE = re.compile(
    rf"\b(?P<kind>rough|smooth|frictionless|icy|slippery)\s+(?:\w+,?\s+){{0,2}}?{_SURFACE}",
    re.IGNORECASE,
)
_IS_ADJECTIVE = re.compile(
    rf"\b{_SURFACE}\s+(?:is|are)\s+(?:\w+\s+)?(?P<kind>rough|smooth|frictionless)\b",
    re.IGNORECASE,
)
# A coefficient's surface written straight after it: "0.5 at the floor".
_THEN_SURFACE = re.compile(
    rf"\s*+(?:is\s+)?(?:at|on|for|with|of)\s+(?:the\s+)?(?:\w+\s+)?{_SURFACE}", re.IGNORECASE
)
# A surface named as where friction acts: "between the ladder and the wall", "at the floor",
# "the wall's coefficient"; never "leans against a wall".
_FRICTION_SURFACE = re.compile(
    r"(?:\b(?:between|at|on|of|with|for)\s+(?:the\s+)?(?:(?:ladder|it)\s+and\s+(?:the\s+)?)?"
    r"(?:\w+\s+)?|\b(?=(?:walls?|ground|floor)(?:'s\b|\s+(?:coefficient|friction))))" + _SURFACE,
    re.IGNORECASE,
)
# What a stated angle is measured from, grammatically joined to it: "at 60° to the ground",
# "makes 20° with the wall", "an angle of 60° between the ladder and the ground". "inclined
# at 60° leans against a smooth wall" says from nothing (review of #3125).
_FROM_WHAT = re.compile(
    r"\s*+(?:to|with|from|above|between\s+(?:it|the\s+ladder)\s+and)\s+"
    r"(?:the\s+|a\s+)?(?:\w+,?\s+){0,2}?"
    r"(?:(?P<ground>ground|floor|horizontal)|(?P<wall>wall|vertical))\b",
    re.IGNORECASE,
)
# A ladder's own weight or mass, by the words joined to its value ("a ladder of weight
# 150 N", "the ladder's mass is 20 kg", "a 20 kg ladder").
_OWN_BEFORE = own_weight_before("ladders?")
_OWN_AFTER = own_weight_after("ladders?")
_MASS = dimension_of("kg")
_FORCE = dimension_of("N")
_LENGTH = 4.0
_SHOWN_ANGLE = 60.0


def ladder_picture(text: str) -> RigPicture | None:
    """The ladder against the wall and the forces on it, or None when the words set no
    ladder against a wall, or anything the picture does not account for: something else on
    it or acting on it, a weight other than its own, one not at its middle, a floor with no
    friction, or a statement of friction it cannot place."""
    if not _against_the_wall(text) or _ON_IT.search(text) or _NOT_UNIFORM.search(text):
        return None
    friction = _friction_at(text)
    if friction is None or not _weights_are_its_own(text):
        return None
    rough_wall = friction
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


def _against_the_wall(text: str) -> bool:
    """A sentence names the ladder, then a verb that sets it, then the wall."""
    for sentence in _SENTENCE.findall(text):
        ladder = LADDER.search(sentence)
        sets = _SETS.search(sentence, ladder.end()) if ladder else None
        if sets is not None and _WALL.search(sentence, sets.end()):
            return True
    return False


def _friction_at(text: str) -> bool | None:
    """Whether the wall has friction (the floor always does here); None when the floor has
    none or anything said of friction cannot be placed. Each statement binds to the surface
    its own words name (review of #3125): an adjective to the surface after it ("a smooth
    horizontal floor", "a rough vertical wall") or a surface that "is" it; a denial to the
    surfaces of its clause ("no friction between the ladder and the floor"); a coefficient
    to the surface written straight after it ("0.5 at the floor"), else to the last one its
    sentence names as where friction acts ("… the ground is 0.4, and between the ladder and
    the wall is 0.3"). A statement no surface takes, two that disagree, or friction at the
    wall named but neither given nor denied ("find the friction at the wall") is None."""
    said: dict[str, set[bool]] = {"wall": set(), "ground": set()}
    for match in (*_ADJECTIVE.finditer(text), *_IS_ADJECTIVE.finditer(text)):
        said[_surface(match)].add(match["kind"].lower() == "rough")
    asked_at_wall = False
    for sentence in _SENTENCE.findall(text):
        if _FRICTION.search(sentence) is None:
            continue
        if _RESPECTIVELY.search(sentence):
            return None
        for clause in _CLAUSE.findall(sentence):
            if _FRICTION.search(clause) is None:
                continue
            surfaces = {_surface(match) for match in _SURFACES.finditer(clause)}
            if _DENIED.search(clause):
                if not surfaces:
                    return None  # "there is no friction": at the floor too
                for surface in surfaces:
                    said[surface].add(False)
            elif "wall" in surfaces:
                asked_at_wall = True
        for given in scan_givens(sentence):
            if given.dimension is not None:
                continue
            given_at = _coefficients_surface(sentence, given.start, given.end)
            if given_at is None:
                return None
            said[given_at].add(given.value > 0)
    if False in said["ground"] or len(said["wall"]) > 1:
        return None
    if said["wall"]:
        return True in said["wall"]
    return None if asked_at_wall else False


def _surface(match: re.Match[str]) -> str:
    return "wall" if match["wall"] else "ground"


def _coefficients_surface(sentence: str, start: int, end: int) -> str | None:
    """The surface a coefficient between ``start`` and ``end`` is given at, or None."""
    after = _THEN_SURFACE.match(sentence, end)
    if after is not None:
        return _surface(after)
    named = list(_FRICTION_SURFACE.finditer(sentence, 0, start))
    if not named:
        return None
    return _surface(named[-1])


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
    the wall, as the words joined to it say ("to the ground", "with the wall"); None when no
    angle is stated, or none says from what."""
    for match in ANGLE.finditer(text):
        deg = float(match[1])
        if not 0 < deg < 90:
            continue
        reference = _FROM_WHAT.match(text, match.end())
        if reference is not None:
            return deg if reference.group("ground") else 90.0 - deg
    return None
