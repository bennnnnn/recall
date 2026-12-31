"""Clip the visible window against every affine inequality in a conjunction."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations

from app.modules.math.schemas.plot import Coordinate, PlotCurve, PlotGraphSpec, PlotLine, PlotRegion
from app.modules.math.solve.inequality_graph import affine_inequality_graph_spec

type Point = tuple[Fraction, Fraction]


@dataclass(frozen=True)
class _Edge:
    """An oriented edge, with nonpositive values on the shaded side."""

    a: Fraction
    b: Fraction
    c: Fraction
    strict: bool
    label: str

    def value(self, p: Point) -> Fraction:
        return self.a * p[0] + self.b * p[1] - self.c

    def clip(self, polygon: list[Point]) -> list[Point]:
        result: list[Point] = []
        for i, end in enumerate(polygon):
            start = polygon[i - 1]
            u, v = self.value(start), self.value(end)
            if u * v < 0:
                result.append(
                    ((u * end[0] - v * start[0]) / (u - v), (u * end[1] - v * start[1]) / (u - v))
                )
            if v <= 0:
                result.append(end)
        return result


def _edge(expression: str) -> _Edge | None:
    spec = affine_inequality_graph_spec(expression, in_system=True)
    if not spec or spec.a is None or spec.b is None or spec.c is None or not spec.comparator:
        return None
    sign = 1 if spec.comparator.startswith("<") else -1
    a, b, c = (sign * Fraction(str(v)) for v in (spec.a, spec.b, spec.c))
    label = expression.replace("<=", "≤").replace(">=", "≥")
    if len(label) > 48 or not (a or b):
        return None
    return _Edge(a, b, c, len(spec.comparator) == 1, label)


def _window(edges: list[_Edge]) -> list[Point] | None:
    """Fit intercepts and corners, including those well beyond the default axes."""
    values = [abs(e.c / k) for e in edges for k in (e.a, e.b) if k]
    for p, q in combinations(edges, 2):
        det = p.a * q.b - p.b * q.a
        if det:
            values.extend((abs((p.c * q.b - p.b * q.c) / det), abs((p.a * q.c - p.c * q.a) / det)))
    radius = max(Fraction(5), max(values) * Fraction(5, 4))
    if radius > 10**6:
        return None
    return [(-radius, -radius), (radius, -radius), (radius, radius), (-radius, radius)]


def _coords(polygon: list[Point]) -> list[Coordinate]:
    return [(float(x), float(y)) for x, y in polygon]


def intersection_plot(expressions: list[str]) -> PlotGraphSpec | None:
    """Never present a partial region or fill a zero-area solution."""
    if not 2 <= len(expressions) <= 4:
        return None
    edges: list[_Edge] = []
    for expression in expressions:
        edge = _edge(expression)
        if not edge:
            return None
        edges.append(edge)
    if not any(e.a for e in edges) or not any(e.b for e in edges):
        return None
    window = _window(edges)
    if not window:
        return None
    polygon = window
    curves: list[PlotCurve] = []
    lines: list[PlotLine] = []
    for index, edge in enumerate(edges):
        polygon = edge.clip(polygon)
        if len(polygon) < 3:
            return None
        boundary = _coords([p for p in edge.clip(window) if edge.value(p) == 0])
        if len(boundary) != 2:
            return None
        if edge.strict:
            # Both phone canvases dash a finite segment and draw a curve solid.
            lines.append(
                PlotLine(
                    start=boundary[0],
                    end=boundary[1],
                    role="segment",
                    label=edge.label,
                    color=index,
                )
            )
        else:
            curves.append(PlotCurve(segments=[boundary], label=edge.label, color=index))
    lo, hi = float(window[0][0]), float(window[2][0])
    return PlotGraphSpec(
        x_min=lo,
        x_max=hi,
        y_min=lo,
        y_max=hi,
        curves=curves,
        lines=lines,
        regions=[PlotRegion(points=_coords(polygon))],
    )
