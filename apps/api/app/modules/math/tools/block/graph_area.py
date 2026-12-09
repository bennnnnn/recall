"""A graph of an earlier problem with the area it asked shaded (``MathIntent.graph_area``).

The curve, the region and the window are the checked plot's (``math.drawing.plot``): the
items are the server's own reading of the problem, never a reply's description, stated to
the plot's checks as the reading says them. A region the plot cannot shade (an area across
a pole) leaves the graph as it was.
"""

from __future__ import annotations

from pydantic import ValidationError
from sympy import latex

from app.modules.math.drawing.plot import plot_spec
from app.modules.math.drawing.plot_items import Curve, Shade
from app.modules.math.schemas import GraphArea
from app.modules.math.schemas.plot import PlotGraphSpec
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.solve.parse import parse_expression

_X_AXIS = "0"


def shaded_area(area: GraphArea | None) -> tuple[PlotGraphSpec, str] | None:
    """The graph with ``area`` shaded and its line, or None: the plain graph then."""
    if area is None:
        return None
    spec = _shaded_plot(area)
    caption = _caption(area) if spec is not None else None
    if spec is None or caption is None:
        return None
    return spec, caption


def _shaded_plot(area: GraphArea) -> PlotGraphSpec | None:
    other = "x-axis" if area.other == _X_AXIS else "g"
    try:
        items = [("curve", Curve(item="curve", name="f", y=area.curve))]
        if area.other != _X_AXIS:
            items.append(("curve", Curve(item="curve", name="g", y=area.other)))
        shade = Shade.model_validate(
            {"item": "shade", "between": ["f", other], "from": area.start, "to": area.end}
        )
    except ValidationError:
        return None
    edge = "the x-axis" if area.other == _X_AXIS else f"y = {area.other}"
    stated = f"the area between y = {area.curve} and {edge} from x = {area.start} to x = {area.end}"
    spec = plot_spec([*items, ("shade", shade)], [stated])
    return spec if spec is not None and spec.regions else None


def _caption(area: GraphArea) -> str | None:
    """The graph's line: which region is shaded, typeset."""
    with sympy_decline() as declined:
        curve = latex(parse_expression(area.curve, ["x"]))
        other = latex(parse_expression(area.other, ["x"]))
        start = latex(parse_expression(area.start, []))
        end = latex(parse_expression(area.end, []))
    if declined:
        return None
    edge = "the x-axis" if area.other == _X_AXIS else f"$y = {other}$"
    return (
        f"The shaded region is the area between $y = {curve}$ and {edge} "
        f"from $x = {start}$ to $x = {end}$."
    )
