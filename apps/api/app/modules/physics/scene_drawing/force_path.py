"""Signed area of an explicitly piecewise-linear force profile."""

from __future__ import annotations

import math
import re
from itertools import pairwise

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.display import given_number
from app.modules.physics.scene_drawing.describe import conditional_setup
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.work_direction import conflicting_work_direction, work_angle

_AXES = re.compile(
    r"\b(?:force|F)\s*(?:[-\u2013\u2212]|vs\.?|versus|against)\s*(time|t|displacement|distance|position|x)\b",
    re.I,
)
_STEP = re.compile(r"\bthen\b", re.I)
_CHANGE = re.compile(
    r"\blinearly\s+(?P<start>from\s+@force\s+)?to\s+(?P<end>@force|zero)"
    r"\s+(?P<at>in|over|by|at)\s+@axis\b",
    re.I,
)


def _segment(
    text: str, unit: str, previous: float | None
) -> tuple[float, float, float, bool] | None:
    stated = Stated.of(text)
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
    start = values[0] if match["start"] else previous
    if start is None or (previous is not None and start != previous):
        return None
    end = values[-2] if match["end"] == "@force" else 0.0
    return start, end, values[-1], match["at"].casefold() in ("at", "by")


def _vertices(text: str, unit: str) -> list[tuple[float, float]]:
    """Follow a continuous path from the origin of the horizontal axis.
    'In' and 'over' give increments. 'By' and 'at' give endpoints."""
    parts = _STEP.split(text)
    if len(parts) > 10 or "@" in text:
        return []
    points: list[tuple[float, float]] = []
    x = 0.0
    for part in parts:
        segment = _segment(part, unit, points[-1][1] if points else None)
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


def force_path(question: str) -> GraphBlockSpec | None:
    axes = _AXES.findall(question)
    if len(axes) != 1 or conditional_setup(question):
        return None
    time = axes[0].casefold() in ("t", "time")
    # "Force against displacement" names the axes. It says nothing about
    # the direction of the force relative to the motion. The plot is of the
    # given force, so never silently treat its magnitude as a projection.
    setup = _AXES.sub(" ", question)
    if not time and (
        conflicting_work_direction(setup) or work_angle(setup) not in (None, (0.0, "deg"))
    ):
        return None
    var, unit = ("t", "s") if time else ("x", "m")
    vertices = _vertices(question, unit)
    if not vertices:
        return None
    area = 0.0
    points = []
    for (x0, y0), (x1, y1) in pairwise(vertices):
        area += (x1 - x0) * (y0 + y1) / 2
        if not math.isfinite(area) or not math.isfinite(y1 - y0):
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
        shade_to_zero=True,
        title=f"Signed area = {given_number(area)} N·{unit}",
    )
