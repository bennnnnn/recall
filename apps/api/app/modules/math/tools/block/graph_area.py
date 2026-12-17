"""A graph with the area a definite integral measures shaded under its curve.

Drawn for an earlier problem ("graph it" after its integral, ``MathIntent.graph_area``), and
under every definite integral the server solves (``with_area_graph``): the curve y = f(x) with
the region between it and the x-axis shaded from one limit to the other, a part below the
axis in its own colour (owner, 2026-12-14: "the graph showing the shaded area was supposed
to be shown!"). The curve, the region and the window are the checked plot's
(``math.drawing.plot``): the items are the server's own reading of the problem, never a
reply's description, stated to the plot's checks as the reading says them. A region the
plot cannot shade (an area across a pole) leaves the graph as it was, and the integral with
no picture.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError
from sympy import latex

from app.modules.math.drawing.plot import plot_spec
from app.modules.math.drawing.plot_items import Curve, Shade
from app.modules.math.schemas import GraphArea, MathIntent
from app.modules.math.schemas.plot import PlotGraphSpec
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.solve.parse import parse_expression

if TYPE_CHECKING:
    from app.services.solving import VerifiedMathBlock

_X_AXIS = "0"
# The colour the plot shades a part above the x-axis in; a part below has its own
# (``drawing.plot_regions``).
_ABOVE_COLOR = 0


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


def with_area_graph(block: VerifiedMathBlock, intent: MathIntent) -> VerifiedMathBlock:
    """A definite integral's block with its area shaded under its curve beside the card,
    finalize puts it under the reply (``math.fence``); the block as it was for any other
    reading (``graph_followup.area_of``: an indefinite or improper integral, a double one, a
    variable other than x) or an area the plot cannot shade."""
    shaded = integral_plot(intent)
    if shaded is None:
        return block
    spec, line = shaded
    return replace(
        block, text=f"{block.text}\n{line}", canonical_fences=[*block.canonical_fences, spec]
    )


def integral_plot(intent: MathIntent) -> tuple[dict[str, Any], str] | None:
    """The checked plot and explanatory note shared by subject and tool solves."""
    from app.modules.math.tools.graph_followup import area_of

    shaded = shaded_area(area_of(intent))
    if shaded is None:
        return None
    spec, caption = shaded
    below = any(region.color != _ABOVE_COLOR for region in spec.regions)
    signed = (
        " The part below the x-axis is shaded in another colour. "
        "Reversing the limits reverses the sign of the integral."
        if below
        else ""
    )
    line = (
        f"Verified graph (SymPy): {caption}{signed} The app draws this graph under the "
        "reply; do not draw it."
    )
    return spec.model_dump(), line
