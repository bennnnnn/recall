"""Simple machines with paired input and output forces and distances.

Bind each measurement by its own labels and dimension, independently of
the order of the question. The same four quantities describe a lever
and an inclined plane. A diagram of the givens claims no equilibrium.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.modules.physics.catalog import formula_spec
from app.modules.physics.display import given_number
from app.modules.physics.scene_drawing.describe import conditional_setup
from app.modules.physics.scene_drawing.gears import gear_scene
from app.modules.physics.scene_drawing.tackle import EVERY_FORCE, tackle_scene
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec, SimulationBody, SimulationVector
from app.modules.physics.unread import unread_in_request
from app.modules.physics.vertical_work import downward_displacement
from app.modules.turn_reading.see_request import asks_for_a_drawing
from app.services.solving import VerifiedPhysicsBlock

_LEVER = re.compile(r"\blever\b", re.I)
_RAMP = re.compile(r"\b(?:ramp|inclined plane|slope|plank)\b", re.I)
_ORDERS = (
    ("first", "1st", "1", "i"),
    ("second", "2nd", "2", "ii"),
    ("third", "3rd", "3", "iii"),
)
_ORDER = {label: n for n, group in enumerate(_ORDERS, 1) for label in group}
_TOKEN = "|".join(_ORDER)
_CLASS = re.compile(rf"\b({_TOKEN})[ -]+class\b|\bclass[ -]+({_TOKEN})\b")
_DOWN = re.compile(r"\bdown(?:hill|slope|wards?)?\b", re.I)
_UP = re.compile(r"\bup(?:hill|slope|wards?)?\b", re.I)
# A motion direction alone cannot determine the applied force (e.g. braking).
_DRIVE = re.compile(
    r"\b(?:push(?:es|ed|ing)?|pull(?:s|ed|ing)?|effort)"
    r"(?:\s+(?:is|acts?|directed|applied|points?))*\s*$",
    re.I,
)
# A schematic with the load and effort alone is not a free-body diagram.
_OTHER = re.compile(
    r"\b(?:pulleys?|gears?|fulcrums|levers|ramps|reactions?|"
    r"horizontal(?:ly)?|vertical(?:ly)?|left|right|perpendicular|"
    r"accelerat\w*|frictional force|not|instead|except)\b",
    re.I,
)


# A lever with a weight of its own has a third force, at its middle and never at the load.
_HEAVY_LEVER = re.compile(
    r"\b(?:uniform|(?:lever|bar|beam|rod|plank)(?:['\u2019]?s)?\s+(?:own\s+)?(?:weigh\w*|mass)"
    r"|(?:weight|mass)\s+of\s+(?:the|a|its)\s+(?:lever|bar|beam|rod|plank)|own\s+weight)\b",
    re.I,
)


@dataclass(frozen=True)
class _Machine:
    effort: float
    load: float
    drive: float
    lift: float
    effort_sign: float | None = None
    load_sign: float | None = None


def _attached(before: str, after: str, words: tuple[str, ...]) -> bool:
    names = "|".join(re.escape(w) for w in words)
    return bool(
        re.search(rf"\b(?:{names})\s*(?:(?:of|is|=|:)\s*)?$", before, re.I)
        or re.match(rf"\s*(?:{names})\b", after, re.I)
    )


def _read(question: str, lever: bool) -> _Machine | None:
    stated = Stated.of(question)
    if len(stated.left) != 4 or unread_in_request(stated.text):
        return None
    law = formula_spec("machine_velocity_ratio_incline")
    if law is None:
        return None
    labels = {v.name: v.words for v in law.variables}
    distances = (
        (("effort arm", "input arm"), ("load arm", "resistance arm", "output arm"))
        if lever
        else (
            (*labels["incline_length"], "ramp", "plank", "inclined plane"),
            (*labels["incline_height"], "rising"),
        )
    )
    forces = (labels["F_in"], labels["F_out"])
    roles = {
        dimension_of("N"): (("effort", "load"), forces),
        dimension_of("m"): (("drive", "lift"), distances),
    }
    found: dict[str, float] = {}
    # Explicit arrow directions belong to the adjacent force, independent
    # of the order in which the measurements are stated. An unattached
    # direction might describe motion instead, so don't guess its force.
    directions = (
        {
            match.start(): sign
            for pattern, sign in ((_UP, 1), (_DOWN, -1))
            for match in pattern.finditer(stated.text)
        }
        if lever
        else {}
    )
    for g in stated.left:
        if g.dimension not in roles or g.si is None or not math.isfinite(g.si) or g.si <= 0:
            return None
        before, after = stated.text[: g.start], stated.text[stated.after_at(g) :]
        keys, descriptions = roles[g.dimension]
        matches = [
            key
            for key, names in zip(keys, descriptions, strict=True)
            if _attached(before, after, names)
        ]
        if len(matches) != 1 or matches[0] in found:
            return None
        found[matches[0]] = g.si
        if directions and g.dimension == dimension_of("N"):
            at = len(stated.text) - len(after.lstrip())
            if at in directions:
                found[matches[0] + "_sign"] = directions.pop(at)
    return None if directions else _Machine(**found)


def machine_scene(question: str) -> SimulationBlockSpec | None:
    if (pair := gear_scene(question) or tackle_scene(question)) is not None:
        return pair
    lever = bool(_LEVER.search(question))
    if (
        lever == bool(_RAMP.search(question))
        or _OTHER.search(question)
        or EVERY_FORCE.search(question)
        or conditional_setup(question)
        or (lever and _HEAVY_LEVER.search(question))
    ):
        return None
    m = _read(question, lever)
    if m is None:
        return None
    # Keep every dimension and label representable in a phone viewport.
    if not 0.05 <= m.lift / m.drive <= 20 or not 0.05 <= m.effort / m.load <= 20:
        return None
    if not math.isfinite(m.drive + m.lift) or m.drive * 0.045 == 0:
        return None
    if any(len(given_number(v)) > 14 for v in (m.drive, m.lift, m.effort, m.load)):
        return None
    return _lever(m, question) if lever else _ramp(m, question)


def _measure(anchor: list[float], dx: float, dy: float, value: float) -> SimulationVector:
    return SimulationVector(
        anchor=anchor, dx=dx, dy=dy, role="measure", label=f"{given_number(value)} m"
    )


def _lever(m: _Machine, question: str) -> SimulationBlockSpec | None:
    classes = _CLASS.findall(question.lower())
    if len(classes) > 1 or len(classes) != len(re.findall(r"\bclass\b", question, re.I)):
        return None
    # Without a named class, show one possible arrangement explicitly, unless the question
    # says on which side of the pivot each force stands.
    if not classes and re.search(r"\b(?:sides?|between)\b", question, re.I):
        return None
    kind = _ORDER[classes[0][0] or classes[0][1]] if classes else 1
    if kind != 1 and (m.drive == m.lift or (m.drive > m.lift) != (kind == 2)):
        return None
    a = -m.drive if kind == 1 else m.drive
    b = m.lift
    left, right = min(a, 0), max(b, a)
    span = right - left
    sign = m.effort_sign or (-1 if kind == 1 else 1)
    load_sign = m.load_sign or -1
    return SimulationBlockSpec(
        type="lever",
        title=f"Class {kind} lever" if classes else "Example · first-class lever",
        beam=[left, 0, right, 0],
        pivot=[0, 0],
        x_min=left - span * 0.16,
        x_max=right + span * 0.16,
        y_min=-span * 0.48,
        y_max=span * 0.42,
        vectors=[
            SimulationVector(
                anchor=[a, 0], dx=0, dy=sign * m.effort, label=f"Effort {given_number(m.effort)} N"
            ),
            SimulationVector(
                anchor=[b, 0], dx=0, dy=load_sign * m.load, label=f"Load {given_number(m.load)} N"
            ),
            _measure([0, span * 0.14], a, 0, m.drive),
            _measure([0, span * (0.14 if kind == 1 else -0.14)], b, 0, m.lift),
        ],
        alt=(
            f"Class {kind} lever example. Effort {given_number(m.effort)} N "
            f"{'up' if sign > 0 else 'down'} at {given_number(m.drive)} m and "
            f"load {given_number(m.load)} N {'up' if load_sign > 0 else 'down'} "
            f"at {given_number(m.lift)} m from the pivot."
        ),
    )


def _drive_sign(question: str) -> int | None:
    down = _DOWN.search(question)
    if not down:
        return None if downward_displacement(question, 0, len(question)) else 1
    if _UP.search(question) or _DOWN.search(question, down.end()):
        return None
    # Accept a direction attached to an applied effort. Do not transfer a
    # direction across a clause or through another action.
    return -1 if _DRIVE.search(question[: down.start()]) else None


def _ramp(m: _Machine, question: str) -> SimulationBlockSpec | None:
    sign = _drive_sign(question)
    if sign is None or m.lift >= m.drive:
        return None
    sine = m.lift / m.drive
    cosine = math.sqrt(1 - sine * sine)
    width = m.drive * cosine
    r = 0.045 * m.drive
    centre = [width * 0.52 - r * sine, m.lift * 0.52 + r * cosine]
    return SimulationBlockSpec(
        type="incline",
        title="Ramp · effort and load",
        bodies=[SimulationBody(shape="box", radius=r, path=[centre, centre])],
        ground=True,
        incline_deg=-math.degrees(math.asin(sine)),
        x_min=-m.drive * 0.1,
        x_max=width,
        y_min=-m.drive * 0.22,
        y_max=m.lift + m.drive * 0.32,
        vectors=[
            SimulationVector(
                anchor=centre,
                dx=sign * cosine * m.effort,
                dy=sign * sine * m.effort,
                label=f"Effort {given_number(m.effort)} N",
            ),
            SimulationVector(
                anchor=centre, dx=0, dy=-m.load, label=f"Load {given_number(m.load)} N"
            ),
            _measure([-sine * 0.18 * m.drive, cosine * 0.18 * m.drive], width, m.lift, m.drive),
            _measure([width, 0], 0, m.lift, m.lift),
        ],
        alt=(
            f"A {given_number(m.drive)} m ramp rises {given_number(m.lift)} m. "
            f"Effort {given_number(m.effort)} N {'up' if sign > 0 else 'down'} the ramp, "
            f"load {given_number(m.load)} N down."
        ),
    )


def lever_picture_block(question: str) -> VerifiedPhysicsBlock | None:
    """The same signed geometry drives the drawing and the explanation."""
    if not _LEVER.search(question) or not _CLASS.search(question.lower()):
        return None
    if not any(asks_for_a_drawing(part) for part in re.split(r"[.!?]\s+", question)):
        return None
    scene = machine_scene(question)
    if scene is None or scene.type != "lever":
        return None
    effort, load, drive, lift = scene.vectors
    first, second = drive.dx * effort.dy, lift.dx * load.dy
    if not math.isfinite(first + second):
        return None
    return VerifiedPhysicsBlock(
        subject="physics",
        text=(
            f"The diagram below shows {scene.alt} The signed horizontal distances from "
            f"the pivot are {given_number(drive.dx)} m and {given_number(lift.dx)} m "
            "(right positive). For each vertical force the moment is x times signed force "
            "(up positive). Counterclockwise positive, the two moments in this drawing are "
            f"{given_number(first)} and {given_number(second)} N·m, "
            f"net moment {given_number(first + second)} N·m. "
            "Explain only what was requested. For a drawing alone describe the positions "
            "and arrows briefly. Do not add a balance calculation or draw a second diagram."
        ),
        canonical_fence=scene.model_dump(),
        allow_direct=False,
        picture_only=True,
    )
