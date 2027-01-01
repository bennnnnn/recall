"""Signed area of an explicitly piecewise-linear force profile."""

from __future__ import annotations

import math
import re
from itertools import pairwise

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.ask import ask_clause
from app.modules.physics.display import given_number
from app.modules.physics.scene_drawing.describe import conditional_setup
from app.modules.physics.scene_drawing.setup import without_picture_requests
from app.modules.physics.scene_drawing.values import Stated, dimension_of, plain_text
from app.modules.physics.unread import unread_in_request
from app.modules.physics.work_direction import (
    conflicting_work_direction,
    relative_to_motion,
    work_angle,
)
from app.services.law_binding.ask import ASK_VERBS
from app.services.stem.school_rounding import without_asked_rounding

_AXES = re.compile(
    r"\b(?:force|F)\s*(?:[-\u2013\u2212]|vs\.?|versus|against)\s*(time|t|displacement|distance|position|extension|x)\b",
    re.I,
)
_STEP = re.compile(r"\bthen\b", re.I)
_CARRIED_ON = re.compile(r"[\s,]*(?:and\s+)?(?:(?:it|F|the force)\s+)?\w+(?:\s+back)?\s*", re.I)
_SHADING = re.compile(
    r"\s*,?\s*\band\s+(?:shade|show|mark|highlight)\s+(?:the\s+)?area\b[^.?!;]*", re.I
)
_CHANGE = re.compile(
    r"(?<!\S)linearly\s+(?P<start>from\s+@force\s+)?to\s+(?P<end>@force|zero)"
    r"\s+(?P<at>in|over|by|at)\s+@axis\b",
    re.I,
)


def _instruction(text: str) -> bool:
    """Only a request may follow a complete segment without starting another."""
    rest = _SHADING.sub("", text).strip(" \t\r\n,.;:?!")
    rest = re.sub(r"^and\s+", "", rest, flags=re.I)
    if not rest:
        return True
    request = without_picture_requests(rest)
    return not request or bool(ASK_VERBS.match(request))


def _segment(
    stated: Stated, unit: str, previous: float | None
) -> tuple[float, float, float, bool] | None:
    values: list[float] = []
    names = {dimension_of("N"): "@force", dimension_of(unit): "@axis"}
    pattern = ""
    cursor = 0
    for g in stated.left:
        name = names.get(g.dimension) if g.dimension else None
        if not name or g.si is None or not math.isfinite(g.si) or g.start < cursor:
            return None
        pattern += stated.text[cursor : g.start] + name
        values.append(g.si)
        cursor = stated.after_at(g)
    pattern += stated.text[cursor:]
    match = _CHANGE.search(pattern)
    if not match or len(values) != match[0].count("@") or pattern.count("@") != len(values):
        return None
    # Accept a single affirmative phase. Extra phases can refer to the
    # earlier distance without writing another number.
    prefix = pattern[: match.start()]
    if re.search(r"\b(?:no[nt]|never|linearly)\b|n['\u2019]t\b", prefix, re.I):
        return None
    if not _instruction(pattern[match.end() :]):
        return None
    # A phase that starts where the last one ended says only how the force changes: "then
    # reverses direction and changes" starts on the other side.
    if previous is not None and not match["start"] and not _CARRIED_ON.fullmatch(prefix):
        return None
    start = values[0] if match["start"] else previous
    if previous is not None and start is not None:
        # Only conversion noise may separate the two readings of one endpoint.
        if not math.isclose(start, previous, rel_tol=1e-12):
            return None
        start = previous
    if start is None:
        return None
    end = values[-2] if match["end"] == "@force" else 0.0
    return start, end, values[-1], match["at"].casefold() in ("at", "by")


def _profile_text(text: str, unit: str) -> str | None:
    """Consume a single global angle only when the projection used it."""
    normalized = without_asked_rounding(plain_text(text))
    if unread_in_request(normalized) is not None:
        return None
    stated = Stated.of(normalized)
    angles = [g for g in stated.left if g.dimension == dimension_of("deg")]
    if not angles:
        return normalized
    if len(angles) != 1 or unit != "m":
        return None
    angle = angles[0]
    before, after = stated.text[: angle.start], stated.text[stated.after_at(angle) :]
    projection = work_angle(_AXES.sub(" ", text))
    if (
        projection is None
        or projection not in _PROJECTION
        or angle.si is None
        or not math.isclose(math.radians(projection[0]), angle.si, abs_tol=1e-12)
        or not relative_to_motion(after)
        or _STEP.search(before)
    ):
        return None
    return before + " " + after


def _vertices(text: str, unit: str) -> list[tuple[float, float]]:
    """Follow a continuous path from the origin of the horizontal axis.
    'In' and 'over' give increments. 'By' and 'at' give endpoints."""
    profile = _profile_text(text, unit)
    if profile is None or "@" in profile:
        return []
    parts = _STEP.split(profile)
    if len(parts) > 10:
        return []
    points: list[tuple[float, float]] = []
    x = 0.0
    for part in parts:
        stated = Stated.of(part)
        # An instruction may follow a phase separator. Skip only a
        # standalone request with no additional measurements.
        if not stated.left and not any(c.isdigit() for c in part) and _instruction(part):
            continue
        segment = _segment(stated, unit, points[-1][1] if points else None)
        if not segment:
            return []
        start, end, extent, absolute = segment
        stop = extent if absolute else x + extent
        if not math.isfinite(stop) or stop <= x:
            return []
        if not points:
            points.append((x, start))
        points.append((stop, end))
        x = stop
    return points


def _area(vertices: list[tuple[float, float]]) -> float:
    return sum((x1 - x0) * (y0 + y1) / 2 for (x0, y0), (x1, y1) in pairwise(vertices))


_WHOLE_WORK = re.compile(
    r"\s*(?:the\s+)?(?:magnitude of (?:the )?)?(?:total |net )?work(?: done)?"
    r"(?:\s+(?:done\s+)?by (?:the|this) force)?\s*[.?!]*",
    re.I,
)
_PROJECTION = {(0.0, "deg"): 1, (90.0, "deg"): 0, (180.0, "deg"): -1}


def projected_work(question: str) -> float | None:
    """Independent check on a proposed work value, in joules. Integrate
    only a fully stated path with a single unambiguous direction."""
    setup = _AXES.sub(" ", question)
    angle = work_angle(setup)
    if angle is None or conflicting_work_direction(setup) or conditional_setup(question):
        return None
    factor = _PROJECTION.get(angle)
    if factor is None:
        return None
    vertices = _vertices(question, "m")
    if not vertices:
        return None
    # Compare only when the request is for all of this one force's work. "Over the last
    # quarter", "against friction" and "two identical forces" have another correct value.
    target = ask_clause(without_picture_requests(without_asked_rounding(question)))
    if re.search(r"\bforces\b", setup, re.I) or not target or not _WHOLE_WORK.fullmatch(target):
        return None
    work = factor * _area(vertices)
    return work if math.isfinite(work) else None


def _elastic_line(text: str) -> list[tuple[float, float]]:
    """The through-origin line is justified only in the linear elastic regime."""
    from app.modules.physics.scene_drawing.setup import setup_readings
    from app.modules.physics.solvers.si import params_in_si

    if not re.search(
        r"\b(?:within the elastic limit|hooke['\u2019]?s law|linear spring)\b", text, re.I
    ):
        return []
    if re.search(
        r"\b(?:non[-\s]?linear|beyond|initially|preload\w*|not|compressed|signed|restoring)\b",
        text,
        re.I,
    ):
        return []
    stated = Stated.of(text)
    if len(stated.left) != 2 or unread_in_request(stated.text):
        return []
    values = {g.dimension: g.si for g in stated.left}
    x, f = values.get(dimension_of("m")), values.get(dimension_of("N"))
    if not x or not f or min(x, f) <= 0 or not math.isfinite(x * f):
        return []
    # Reuse the ordinary extension reader when the only ask is the plot.
    setup = without_picture_requests(text)
    for reading in setup_readings(setup + " Find the spring constant.") + setup_readings(text):
        if reading.physics_op == "spring_constant_force" and params_in_si(reading) == {
            "x": x,
            "F": f,
        }:
            return [(0.0, 0.0), (x, f)]
    return []


def force_path(question: str) -> GraphBlockSpec | None:
    axes = _AXES.findall(question)
    if len(axes) != 1 or conditional_setup(question):
        return None
    time = axes[0].casefold() in ("t", "time")
    # "Force against displacement" names the axes. It says nothing about
    # the direction of the force relative to the motion. The plot is of the
    # given force, so never silently treat its magnitude as a projection.
    setup = _AXES.sub(" ", question)
    angle = None if time else work_angle(setup)
    if not time and conflicting_work_direction(setup):
        return None
    if angle is not None and angle not in _PROJECTION:
        return None
    var, unit = ("t", "s") if time else ("x", "m")
    elastic = axes[0].casefold() == "extension"
    if elastic and angle is not None:
        return None
    vertices = _elastic_line(question) if elastic else _vertices(question, unit)
    if not vertices:
        return None
    area = _area(vertices)
    if not math.isfinite(area):
        return None
    title = f"Signed area = {given_number(area)} N·{unit}"
    if elastic:
        title = f"Elastic energy = {given_number(area)} J"
    if angle is not None:
        title = f"Work = {given_number(area * _PROJECTION[angle])} J"
    points = []
    for (x0, y0), (x1, y1) in pairwise(vertices):
        if not math.isfinite(y1 - y0):
            return None
        for i in range(40):
            ratio = i / 40
            points.append([x0 + (x1 - x0) * ratio, y0 + (y1 - y0) * ratio])
    points.append(list(vertices[-1]))
    return GraphBlockSpec(
        type="trajectory",
        variable=var,
        expr=f"F({var})",
        points=points,
        x_min=0,
        x_max=vertices[-1][0],
        x_label=f"{var} ({unit})",
        y_label="F (N)",
        shade_to_zero=angle is None or _PROJECTION[angle] == 1,
        title=title,
    )
