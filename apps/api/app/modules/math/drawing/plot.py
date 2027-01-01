"""A graph's ```draw description (kind "plot") checked and drawn as a ```graph ``plot``.

The curves are checked first (``plot_check``): with none of them the question's, there is
no picture. Each other item is checked on its own against the curves and the question
(``plot_marks``, ``plot_regions``) and left out when it fails; ``plot_draw`` fits the window
and writes every coordinate.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from sympy import Symbol

from app.modules.math.drawing import plot_marks, plot_regions, plot_solid, plot_volumes
from app.modules.math.drawing.plot_check import asked_places, asks_pair_crossing, reach
from app.modules.math.drawing.plot_comparisons import comparison_curves
from app.modules.math.drawing.plot_curves import add_curves
from app.modules.math.drawing.plot_draw import draw_plot
from app.modules.math.drawing.plot_enclosed import complete_enclosure
from app.modules.math.drawing.plot_items import (
    Asymptotes,
    Average,
    Axis,
    AxisNames,
    Curve,
    KeyPoints,
    Line,
    Nearest,
    Point,
    Rectangles,
    Shade,
    Slice,
    Solid,
    Touching,
)
from app.modules.math.drawing.plot_pieces import formula, formula_shape
from app.modules.math.drawing.plot_question import (
    PlotQuestion,
    Written,
    adds_onto_a_graph,
    graph_before,
    read_plot_question,
    writes_a_curve,
)
from app.modules.math.drawing.plot_scene import DrawnCurve, Scene
from app.modules.math.drawing.plot_window import cycle_window
from app.modules.math.drawing.real_curve import X
from app.modules.math.match.homework_cues import asks_for_a_series
from app.modules.math.schemas.plot import PlotGraphSpec
from app.modules.math.tool_check import same_value, written_relations, written_values
from app.services.stem.card_text import without_emphasis
from app.services.stem.graph_facts import GraphFactReader
from app.services.stem.latex_markup import without_markup
from app.services.text.md_fence_scan import strip_closed_fences

logger = logging.getLogger(__name__)
_MOST_LINE_CURVES = 4
_X, _Y = Symbol("x"), Symbol("y")


def plot_spec(
    items: list[tuple[str, Any | None]],
    texts: Sequence[str],
    reply: str = "",
    facts: GraphFactReader | None = None,
) -> PlotGraphSpec | None:
    """The checked graph of ``items`` (``vocabulary.read_items``), or None. ``reply``: the
    reply's text, whose working the server's labels are held to; ``facts``: the turn's
    subject's reader of the question's words (``read_plot_question``)."""
    read = _axes_by_name([item for _name, item in items if item is not None])
    onto = _onto_earlier_graph(read, texts)
    question = read_plot_question(texts, facts, onto_earlier=onto)
    if facts is None and texts and not onto:
        # "Now graph it" is held to the message that wrote the family, values included; only
        # a message that asks for the comparison itself has its members added.
        written = next((text for text in texts if writes_a_curve(text)), texts[0])
        source = texts[0] if written is texts[0] or asks_for_a_series(texts[0]) else written
        question, generated = comparison_curves(source, question)
        if source is texts[0]:
            read.extend(generated)
    if onto:
        read = [*_earlier_curves(read, question), *read]
    # A solver graph may be replaced by this plot. Its sampled coordinates
    # are neither written working nor evidence for an answer label.
    working = _both_signs(strip_closed_fences(reply, "graph"))
    scene = Scene(
        reply_values=tuple(written_values(without_emphasis(working))),
        reply_lines=written_lines(working),
        asked=tuple(asked_places(question)),
    )
    add_curves(read, question, scene)
    if texts and not question.x_intervals and (window := cycle_window(scene, texts[0])):
        # Locate roots and turning points in the same interval that we draw.
        scene.cycle_window = window
        next(iter(scene.curves.values())).search = window
    if not scene.curves:
        _lines_as_curves(scene, reach(question))
    if not scene.curves:
        return None
    # A two-edge graph can be complete except for the requested marks.
    # Use the same verified coordinates and label checks as explicit marks.
    if (
        "crossings" in scene.asked
        and len(scene.curves) + len(scene.lines) == 2
        and all(
            isinstance(item, AxisNames | Curve | Line | Point | KeyPoints | Written)
            for item in read
        )
    ):
        if {"roots", "y-axis"}.intersection(scene.asked):
            _lines_as_curves(scene, reach(question))
            for name in scene.curves:
                if not any(
                    isinstance(i, KeyPoints) and i.of == name and "intercepts" in i.show
                    for i in read
                ):
                    read.append(KeyPoints(item="points", of=name, show=["intercepts"]))
        if asks_pair_crossing(question) and not any(
            isinstance(item, KeyPoints) and item.of in scene.curves and "crossings" in item.show
            for item in read
        ):
            # A curve with a hole has two spans; its crossings are looked for from the other.
            target = next(
                (n for n, c in scene.curves.items() if c.single), next(iter(scene.curves))
            )
            read.insert(0, KeyPoints(item="points", of=target, show=["crossings"]))
    # A slice and a solid are cut from a region and turned about an axis: they come last.
    for item in sorted(read, key=lambda found: isinstance(found, Slice | Solid)):
        try:
            _add(item, question, scene)
        except Exception:  # SymPy's and numpy's own errors included: that item is left out.
            logger.info("plot item %s failed", type(item).__name__, exc_info=True)
    if not question.x_intervals:
        complete_enclosure(question.words, scene)
    return draw_plot(scene)


def _onto_earlier_graph(read: list[Any], texts: Sequence[str]) -> bool:
    """The last message adds its curve to the graph earlier messages drew: it says so
    ("on the same graph", "add", "too"), or the reply draws the last message's curve and,
    beside it, one only an earlier message writes ("find where y = x - 1 meets it"). An
    earlier curve described alone is no part of a new graph (a motion's v-t graph after
    "Sketch y = x²")."""
    if len(texts) < 2 or not writes_a_curve(texts[0]):
        return False
    if adds_onto_a_graph(texts[0]):
        return True
    own = read_plot_question(texts[:1]).formulas
    earlier = read_plot_question(graph_before(texts[1:])).formulas
    curves = [c for item in read if isinstance(item, Curve) and (c := formula(item.y)) is not None]
    return any(_written(curve, own) for curve in curves) and any(
        _written(curve, earlier) and not _written(curve, own) for curve in curves
    )


def _written(curve: Any, formulas: Sequence[Any]) -> bool:
    return any(w.defines and same_value(w.expr, curve) for w in formulas)


def _earlier_curves(read: list[Any], question: PlotQuestion) -> list[Curve]:
    """The graph's earlier curves the reply's description left out: they stay on it."""
    drawn = [curve for item in read if isinstance(item, Curve) and (curve := formula(item.y))]
    return [
        Curve(item="curve", y=str(w.expr).replace("**", "^"))
        for w in question.formulas
        if w.defines and w.name in ("y", "f", "g", "h") and not _drawn_already(w.expr, drawn)
    ]


def _drawn_already(expr: Any, drawn: Sequence[Any]) -> bool:
    return any(same_value(expr, curve) for curve in drawn)


def _axes_by_name(read: list[Any]) -> list[Any]:
    """A region's edge described as a curve or line y = 0 (or x = 0) is the x-axis (the
    y-axis), an edge every picture has: u5-071 named y = 0 "g" and shaded between f and g."""
    axes: dict[str, str] = {}
    for item in read:
        if not isinstance(item, Curve | Line) or not item.name or getattr(item, "pieces", None):
            continue
        if item.y and not item.x and formula(item.y) == 0:
            axes[item.name] = "x-axis"
        elif item.x and not item.y and formula(item.x, _Y) == 0:
            axes[item.name] = "y-axis"
    if not axes:
        return read
    return [
        item.model_copy(update={"between": [axes.get(n, n) for n in item.between]})
        if isinstance(item, Shade)
        else item
        for item in read
    ]


def _lines_as_curves(scene: Scene, far: float) -> None:
    """A picture of lines alone (a triangle's three sides) draws its stated lines as its
    curves, so shading between them holds as between any curves."""
    for name, line in list(scene.lines.items()):
        if line.vertical is None and len(scene.curves) < _MOST_LINE_CURVES:
            expr = line.slope * X + line.offset
            shape = formula_shape(expr, None)
            curve = DrawnCurve(
                name, line.label, line.color, shape, search=(-far, far), held=line.held
            )
            scene.curves[name] = curve
            del scene.lines[name]


def _both_signs(reply: str) -> str:
    """The working with each ± line written twice, once with each sign: "x = ±2" writes both
    -2 and 2."""
    lines = reply.splitlines()
    signed = [line for line in lines if "\u00b1" in line or "\\pm" in line]
    plus = [line.replace("\u00b1", "+").replace("\\pm", "+") for line in signed]
    minus = [line.replace("\u00b1", "-").replace("\\pm", "-") for line in signed]
    return "\n".join([*lines, *plus, *minus])


def written_lines(reply: str) -> tuple[tuple[float | None, float], ...]:
    """The lines the reply's working writes: y = mx + c as (m, c), x = a as (None, a)."""
    found: list[tuple[float | None, float]] = []
    # Read as text: its markup and emphasis off ("**vertical asymptote at $x = 2$**" read
    # as no line, and g03's x = 2 went unlabelled).
    lines = [without_markup(without_emphasis(line)) for line in reply.splitlines()]
    relations = [relation for line in lines for relation in written_relations(line)]
    for lhs, op, rhs in relations:
        if op != "=" or not isinstance(lhs, Symbol) or not rhs.free_symbols <= {_X}:
            continue
        slope = rhs.diff(_X)
        if str(lhs) == "y" and slope.is_number and slope.is_real:
            found.append((float(slope), float(rhs.subs(_X, 0))))
        elif str(lhs) == "x" and rhs.is_number and rhs.is_real:
            found.append((None, float(rhs)))
    return tuple(found)


def _add(item: Any, question: PlotQuestion, scene: Scene) -> None:
    if isinstance(item, Touching):
        plot_marks.touching(item, question, scene)
    elif isinstance(item, Asymptotes):
        plot_marks.asymptotes(item, scene)
    elif isinstance(item, KeyPoints):
        plot_marks.key_points(item, scene)
    elif isinstance(item, Point):
        plot_marks.point(item, question, scene)
    elif isinstance(item, Nearest):
        plot_marks.nearest(item, question, scene)
    elif isinstance(item, Shade):
        plot_regions.shade(item, question, scene)
    elif isinstance(item, Rectangles):
        plot_regions.rectangles(item, question, scene)
    elif isinstance(item, Axis):
        plot_regions.axis(item, question, scene)
    elif isinstance(item, Average):
        plot_volumes.average(item, question, scene)
    elif isinstance(item, Solid):
        plot_solid.solid_of(scene)
    elif isinstance(item, Slice):
        plot_volumes.slice_of(item, scene)
