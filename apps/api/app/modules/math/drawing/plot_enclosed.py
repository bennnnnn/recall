"""The region three curves or lines enclose, a curved triangle.

Each pair of edges meets once at a corner the server finds; the corners in order along x
cut the region in two, each part lying between the two edges that meet at its outer corner.
It is drawn only when that holds: the edge the two parts share stays on one side of both
others, so the parts close up into one region, and no edge runs through either part.
Otherwise nothing is shaded.
"""

from __future__ import annotations

import re
from itertools import combinations, product
from typing import Any

import numpy as np
from sympy import Float

from app.modules.math.drawing.curve_features import snapped, zeros
from app.modules.math.drawing.plot_check import contains_point, edge_function
from app.modules.math.drawing.plot_items import Shade
from app.modules.math.drawing.plot_labels import point_text
from app.modules.math.drawing.plot_scene import DrawnPoint, DrawnRegion, Scene, Shaded
from app.modules.math.drawing.real_curve import RealFunction, X

_SAMPLES = 120
_MOST_CORNERS = 3
_SHADE = re.compile(r"\b(?:shade|shading|fill)\b")


def _part(
    one: RealFunction, two: RealFunction, a: float, b: float
) -> list[tuple[float, float]] | None:
    ts = np.linspace(a, b, _SAMPLES)
    upper, lower = one.values(ts), two.values(ts)
    if not (np.all(np.isfinite(upper)) and np.all(np.isfinite(lower))):
        return None
    return [
        (float(t), float(v))
        for t, v in [*zip(ts, upper, strict=True), *zip(ts[::-1], lower[::-1], strict=True)]
    ]


def _side(top: RealFunction, other: RealFunction, a: float, b: float) -> float:
    middle = (a + b) / 2
    return float(np.sign(top.at(middle) - other.at(middle)))


def _outside(edge: RealFunction, one: RealFunction, two: RealFunction, a: float, b: float) -> bool:
    """``edge`` runs nowhere strictly between ``one`` and ``two`` on (a, b): b12's region
    under y = 2 - x across [0, 2] had y = x² running through it."""
    ts = np.linspace(a, b, _SAMPLES)[1:-1]
    found, u, v = edge.values(ts), one.values(ts), two.values(ts)
    low, high = np.minimum(u, v), np.maximum(u, v)
    gap = 1e-9 * (1.0 + np.abs(high))
    return not bool(np.any((found > low + gap) & (found < high - gap)))


def complete_enclosure(words: str, scene: Scene) -> None:
    """Complete an omitted bounded region only when the three lines
    determine it uniquely. The ordinary corner and domain checks still apply."""
    if scene.regions or len(scene.curves) + len(scene.lines) != 2:
        return
    # Require one positive instruction naming both a bounded region and its axis. An
    # unrelated axis elsewhere is no third edge, and another instruction's "do not" (label
    # the intersections) is not about the shading.
    told = next((c for c in re.split(r"[.;?!]", words) if _SHADE.search(c)), None)
    if told is None or re.search(
        r"\b(?:not|without|except|outside|y[ -]axis)\b|n['\u2019]t\b", told
    ):
        return
    region = _SHADE.split(told, maxsplit=1)[1]
    if not re.search(r"\b(?:enclosed|bounded|triangle)\b", region):
        return
    # Infer an edge only from the boundary list. Later tasks can name
    # another axis, and an explicit equation is not an omitted boundary.
    if "=" in region or not re.search(
        r"\b(?:and|with|by|against)\s+(?:the\s+)?x[ -]axis\b(?!\s+intercepts?\b)", region
    ):
        return
    names = [*scene.curves, *scene.lines]
    if not scene.curves or not all(names):
        return
    for name in names:
        edge = edge_function(name, scene)
        if edge is None or not edge.expr.is_polynomial(X) or edge.expr.as_poly(X).degree() != 1:
            return
    enclosed(Shade(item="shade", between=[*names, "x-axis"]), scene)


def enclosed(item: Shade, scene: Scene) -> None:
    edges = [edge_function(name, scene) for name in item.between]
    if any(edge is None for edge in edges) or item.wrt != "x":
        return
    fns: list[RealFunction] = [edge for edge in edges if edge is not None]
    reach = max(abs(v) for curve in scene.curves.values() for v in curve.search)
    meets: dict[tuple[int, int], list[float]] = {}
    for i, j in combinations(range(3), 2):
        difference = RealFunction(fns[i].expr - fns[j].expr)
        found = []
        for x in zeros(difference.values, -reach, reach):
            at = snapped(x, [], difference.expr)
            if all(
                (curve := scene.curves.get(item.between[k])) is None or contains_point(curve, at)
                for k in (i, j)
            ):
                found.append(x)
                if len(found) == _MOST_CORNERS:
                    break
        if not found:
            return
        meets[(i, j)] = found
    for corners in product(*meets.values()):
        placed_edges = list(zip(meets.keys(), corners, strict=True))
        # Each edge must exist between its two corners, even when a
        # different pair of edges spans the full width of the triangle.
        if any(
            not curve.covers(*sorted(x for pair, x in placed_edges if i in pair))
            for i, name in enumerate(item.between)
            if (curve := scene.curves.get(name)) is not None
        ):
            continue
        drawn = _drawn(fns, placed_edges)
        if drawn is None:
            continue
        parts, placed = drawn
        for part in parts:
            scene.regions.append(DrawnRegion(part))
        for (i, j), x in placed:
            exact = snapped(x, [], fns[i].expr - fns[j].expr)
            y = fns[i].exact_at(exact) if not exact.is_Float else None
            y = y if y is not None else Float(fns[i].at(x), 12)
            scene.add_point(
                DrawnPoint(
                    float(exact),
                    float(y),
                    point_text(exact, y),
                    held=(float(exact), float(y)),
                    meet=True,
                )
            )
        low, high = min(c for _, c in placed), max(c for _, c in placed)
        scene.shaded.append(Shaded(fns[0], fns[1], low, high, "x"))
        return


def _drawn(fns: list[RealFunction], corners: list[tuple[tuple[int, int], float]]) -> Any:
    ordered = sorted(corners, key=lambda c: c[1])
    (left_pair, a), (_, m), (right_pair, b) = ordered
    if not a < m < b:
        return None
    shared = set(left_pair) & set(right_pair)
    if len(shared) != 1:
        return None
    k = shared.pop()
    left_other = (set(left_pair) - {k}).pop()
    right_other = (set(right_pair) - {k}).pop()
    side = _side(fns[k], fns[left_other], a, m)
    if side == 0 or side != _side(fns[k], fns[right_other], m, b):
        return None
    if not (
        _outside(fns[right_other], fns[k], fns[left_other], a, m)
        and _outside(fns[left_other], fns[k], fns[right_other], m, b)
    ):
        return None  # the third edge runs through a part: no region all three enclose
    first = _part(fns[k], fns[left_other], a, m)
    second = _part(fns[k], fns[right_other], m, b)
    if first is None or second is None:
        return None
    return [first, second], ordered
