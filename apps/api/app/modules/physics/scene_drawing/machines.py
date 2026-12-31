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
from app.modules.physics.scene_drawing.tackle import tackle_scene
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec, SimulationBody, SimulationVector
from app.modules.physics.unread import unread_in_request

_LEVER = re.compile(r"\blever\b", re.I)
_RAMP = re.compile(r"\b(?:ramp|inclined plane|slope|plank)\b", re.I)
_CLASS = re.compile(r"\b(first|second|third|1st|2nd|3rd)[ -]class\b|\bclass\s+([123])\b", re.I)
# A schematic with the load and effort alone is not a free-body diagram.
_OTHER = re.compile(
    r"\b(?:pulleys?|gears?|fulcrums|levers|ramps|free[ -]body|FBD|"
    r"horizontal(?:ly)?|vertical(?:ly)?|left|right|downhill|perpendicular|"
    r"accelerat\w*|frictional force|not|instead|except)\b",
    re.I,
)


@dataclass(frozen=True)
class _Machine:
    effort: float
    load: float
    drive: float
    lift: float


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
    return _Machine(**found)


def machine_scene(question: str) -> SimulationBlockSpec | None:
    if (pair := gear_scene(question) or tackle_scene(question)) is not None:
        return pair
    lever = bool(_LEVER.search(question))
    if (
        lever == bool(_RAMP.search(question))
        or _OTHER.search(question)
        or conditional_setup(question)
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
    return _lever(m, question) if lever else _ramp(m)


def _measure(anchor: list[float], dx: float, dy: float, value: float) -> SimulationVector:
    return SimulationVector(
        anchor=anchor, dx=dx, dy=dy, role="measure", label=f"{given_number(value)} m"
    )


def _lever(m: _Machine, question: str) -> SimulationBlockSpec | None:
    classes = _CLASS.findall(question.lower())
    if len(classes) > 1:
        return None
    # Without a named class, show one possible arrangement explicitly.
    order = (classes[0][0] or classes[0][1])[0] if classes else "1"
    kind = {"f": 1, "s": 2, "t": 3, "1": 1, "2": 2, "3": 3}[order]
    if kind != 1 and (m.drive == m.lift or (m.drive > m.lift) != (kind == 2)):
        return None
    a = -m.drive if kind == 1 else m.drive
    b = m.lift
    left, right = min(a, 0), max(b, a)
    span = right - left
    sign = -1 if kind == 1 else 1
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
                anchor=[b, 0], dx=0, dy=-m.load, label=f"Load {given_number(m.load)} N"
            ),
            _measure([0, span * 0.14], a, 0, m.drive),
            _measure([0, span * (0.14 if kind == 1 else -0.14)], b, 0, m.lift),
        ],
        alt=(
            f"Class {kind} lever example. Effort {given_number(m.effort)} N "
            f"at {given_number(m.drive)} m and load {given_number(m.load)} N "
            f"at {given_number(m.lift)} m from the pivot."
        ),
    )


def _ramp(m: _Machine) -> SimulationBlockSpec | None:
    if m.lift >= m.drive:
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
                dx=cosine * m.effort,
                dy=sine * m.effort,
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
            f"Effort {given_number(m.effort)} N up the ramp, load {given_number(m.load)} N down."
        ),
    )
