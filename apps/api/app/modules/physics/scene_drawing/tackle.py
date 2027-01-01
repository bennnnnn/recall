"""A possible reeving for an ideal block and tackle with n supporting strands."""

from __future__ import annotations

import math
import re

from app.modules.physics.display import given_number
from app.modules.physics.scene_drawing.describe import conditional_setup
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas.simulation import (
    MountedWheel,
    SimulationBlockSpec,
    SimulationSolid,
    SimulationTackle,
    SimulationVector,
)
from app.modules.physics.unread import unread_in_request
from app.services.text.number_text import count_word_pattern, number_word_value, numeric_spans

# A machine's drawing shows its effort and load, not the supports' pushes or the rope's pull
# on the load, so a picture of every force is another one.
EVERY_FORCE = re.compile(
    r"\b(?:free[ -]body|FBD|forces? diagrams?|(?:all|every|each)(?: (?:of )?the)? forces?)\b",
    re.I,
)
# "Pulling the free end up", "to the right": the drawn effort always points down.
_PULLED_ELSEWHERE = re.compile(
    r"\b(?:pull\w*|effort)\b[^.?!]*\b(?:up(?:wards?)?|sideways|left(?:wards?)?|right(?:wards?)?)\b",
    re.I,
)
_SUPPORTS = re.compile(
    rf"(?<![.\w+-])(?P<n>[0-9]|{count_word_pattern()})\s+supporting\s+"
    r"(?:rope\s+)?(?:strands|sections|segments|ropes|strings)\b",
    re.I,
)
_IDEAL = re.compile(
    r"\b(?:(?:assume|assuming)\s+)?(?:an?\s+)?ideal\s+(?:pulley(?:s)?|block and tackle)\b", re.I
)


def _path(n: int) -> SimulationTackle:
    """Cross the gap n times before the free end. An odd count starts
    on the moving block. The last wheel always redirects the pull down."""
    wheels = []
    rope = [[0.0, -4.0 if n % 2 else 4.0]]
    for i in range(n):
        sign = 1 if (n - i) % 2 else -1
        x = 2.0 * i + 1
        y = sign * 2.0
        wheels.append(MountedWheel(centre=[x, y], radius=1, mount=[x, 4.0 * sign]))
        for j in range(17):
            angle = math.pi * j / 16
            rope.append([x - math.cos(angle), y + sign * math.sin(angle)])
    rope.append([2.0 * n, -1.0])
    return SimulationTackle(wheels=wheels, rope=rope)


def tackle_scene(question: str) -> SimulationBlockSpec | None:
    if not _IDEAL.search(question) or re.search(
        r"\b(?:not|non[- ]ideal|accelerat\w*|frictional|inefficient|slips?|upward[s]?|"
        r"horizontal(?:ly)?|at an angle|fixed pulleys?|movable pulleys?)\b",
        question,
        re.I,
    ):
        return None
    if EVERY_FORCE.search(question) or _PULLED_ELSEWHERE.search(question):
        return None
    matches = list(_SUPPORTS.finditer(question))
    if len(matches) != 1:
        return None
    match = matches[0]
    count = match["n"]
    n = int(count) if count.isdigit() else number_word_value(count)
    if n is None or not 2 <= n <= 8:
        return None
    remaining = question[: match.start()] + " " + question[match.end() :]
    if conditional_setup(_IDEAL.sub("", remaining)) or unread_in_request(remaining):
        return None
    # Only the load and optionally its lift. A second force could be
    # the actual effort, a second load or friction. Do not invent a rig.
    stated = Stated.of(remaining)
    if len(numeric_spans(stated.text)) != len(stated.left):
        return None
    quantities = {g.dimension: g for g in stated.left}
    force = quantities.pop(dimension_of("N"), None)
    lift = quantities.pop(dimension_of("m"), None)
    if quantities or not force or len(stated.left) != 1 + int(lift is not None):
        return None
    if not all(g.si is not None and math.isfinite(g.si) and g.si > 0 for g in stated.left):
        return None
    if not (
        re.search(
            r"\b(?:load|weight|lift|lifts)\s*(?:(?:of|is|=)\s*)?$", stated.text[: force.start], re.I
        )
        or re.match(r"\s*load\b", stated.text[stated.after_at(force) :], re.I)
    ):
        return None
    if lift and not re.search(
        r"\b(?:lift|raise)\s+(?:the\s+)?load\s*$", stated.text[: lift.start], re.I
    ):
        return None
    return _diagram(n, force.si) if force.si else None


def _diagram(n: int, load: float) -> SimulationBlockSpec | None:
    effort = load / n
    if effort <= 0 or max(len(given_number(v)) for v in (effort, load)) > 14:
        return None
    pull = f"Effort {given_number(effort)} N"
    weight = f"Load {given_number(load)} N"
    return SimulationBlockSpec(
        type="free_body",
        title=f"Example · {n} supporting strands",
        x_min=-2,
        x_max=2 * n + 2,
        y_min=-7.5,
        y_max=4.6,
        tackle=_path(n),
        solids=[
            SimulationSolid(rect=[-0.3, 4, 2 * n + 0.3, 4.3]),
            SimulationSolid(rect=[-0.3, -4.3, 2 * n - 1.7, -4]),
        ],
        vectors=[
            SimulationVector(anchor=[n - 1, -4.3], dx=0, dy=-load, label=weight),
            SimulationVector(anchor=[2 * n, -1], dx=0, dy=-effort, label=pull, role="result"),
        ],
        alt=(
            f"One possible ideal arrangement. {n} rope strands support the moving block. "
            f"{weight}. {pull} downward at the free end."
        ),
    )
