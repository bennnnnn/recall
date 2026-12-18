"""Plot follow-ups: "graph it" draws the curve or the shape an earlier message named.

``resolve_graph_followup`` rewrites "plot it" from the prior user messages: the one a
model read as "it" (``chat.decision.referent_read``) when the turn has that read, else each one
back to the first plottable. ``drawn_area`` keeps the area that problem asked: "whats the area
under y = 3x^2 from 0 to 2", then "graph it", drew the parabola on [-3, 3] with nothing shaded
(live, 2026-12-08).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

from app.modules.math.schemas.graph import GraphArea
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.tools.extract import extract_math_intent
from app.modules.math.tools.extractors.geometry_request import FIGURE_KINDS
from app.modules.turn_reading.see_request import asks_to_see_moving, see_request_object

if TYPE_CHECKING:
    from app.modules.math.schemas import MathIntent

# "Graph the curve" names the subject as maths does; "graph it" names nothing.
_GRAPH_FOLLOWUP_OBJECTS = frozenset(
    {
        "",
        "it",
        "this",
        "that",
        "the equation",
        "the function",
        "the curve",
        "the parabola",
        "the quadratic",
        "the polynomial",
        "this equation",
        "that equation",
        "this function",
        "that function",
    }
)


def is_graph_followup(text: str) -> bool:
    """True for ``graph it`` / ``plot this equation`` with no new formula."""
    from app.modules.math.match.scan import prepare

    cleaned = prepare(text)
    # A graph is still: "animate it" asks for something it cannot show (review of #3117).
    if not cleaned or asks_to_see_moving(text):
        return False
    return see_request_object(cleaned) in _GRAPH_FOLLOWUP_OBJECTS


def _is_plottable_expr(expr: str) -> bool:
    compact = expr.replace(" ", "")
    if not compact:
        return False
    lower = compact.lower()
    if lower in {"it", "this", "that"}:
        return False
    from app.modules.math.match.letter_runs import has_unknown_english_run

    if has_unknown_english_run(compact):
        return False
    return any(ch.isdigit() for ch in compact) or "x" in lower


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# Written maths, not data: "$x^{2}+y^{2}$", "y = 3".
_FORMULA_MARK = re.compile(r"[\^\\=]|\$[^$]*[a-z][^$]*\$", re.IGNORECASE)


def _holds_data(text: str) -> bool:
    """Two or more numbers in plain words ("math 85, physics 78"), not a formula or one
    number ("$2$", "I have 2 apples")."""
    return len(_NUMBER.findall(text)) >= 2 and _FORMULA_MARK.search(text) is None


# ``y = 3x + 2`` or ``f(x) = x^2`` inside a sentence, one per clause.
# Blanks from where their run opens (quadratic from each of a long run, the regex scan of
# 2026-12-14).
_CLAUSE_SPLIT = re.compile(r"(?<!\s)\s+(?:and|or|vs\.?|versus)\s+|[,;?]", re.IGNORECASE)
_NAMED_FUNCTION = re.compile(r"\b(?:y|f\(x\))\s*=\s*(.+)$")
# ``x + y = 5`` is not ``y = 5``: a term before ``y`` makes it one side of an equation.
_TERM_END = frozenset("+-*/^=).0123456789")
# The typographic minus (U+2212) is a minus; a dash is prose ("this one \u2013 y = 2x + 5").
_MINUSES = str.maketrans({"\u2212": "-"})


def _function_of_x(expr: str) -> bool:
    from app.modules.math.solve.parse import parse_expression

    if not _is_plottable_expr(expr):
        return False
    with sympy_decline() as declined:
        parsed = parse_expression(expr.replace("^", "**"), ["x"])
    return not declined and {str(symbol) for symbol in parsed.free_symbols} <= {"x"}


def _named_functions(text: str) -> list[str]:
    """The curves a sentence names: ``slope of y = 3x + 2 and y = 2x + 3``."""
    found: list[str] = []
    for clause in _CLAUSE_SPLIT.split(text):
        match = _NAMED_FUNCTION.search(clause)
        if match is None:
            continue
        # "x \u2212 y = 1" with a typographic minus is one side of an equation too: it was read
        # as y = 1 and "graph it" after the system drew a flat line (stem-math-a#21).
        before = clause[: match.start()].translate(_MINUSES).rstrip()
        if before and before[-1] in _TERM_END:
            continue
        expr = match.group(1).strip().rstrip(".")
        if expr and _function_of_x(expr) and expr not in found:
            found.append(expr)
    return found


def _bare_function_of_x(text: str) -> str | None:
    """A message that is only an expression in x (``$x^{2}$``, ``sin(x)``): the curve to graph."""
    from app.modules.math.match.scan import prepare
    from app.modules.math.solve.latex_normalize import normalize_latex_to_sympy

    cleaned = prepare(text)
    if not cleaned:
        return None
    expr = normalize_latex_to_sympy(cleaned).strip()
    return expr if "x" in expr.lower() and _function_of_x(expr) else None


def drawing_of(text: str) -> str | None:
    """What "draw it" draws of ``text``: ``graph <curve>``, or the shape the geometry solver
    builds from it ("Triangle are with sides 5, 4, 3"), whose figure is the reply."""
    intent = extract_math_intent(text)
    if intent is not None and intent.kind in FIGURE_KINDS:
        return text
    return _graph_of(text, intent)


def _graph_of(text: str, intent: MathIntent | None) -> str | None:
    source = _plottable_graph_source(text, intent)
    return None if source is None else f"graph {source}"


def _plottable_graph_source(text: str, intent: MathIntent | None) -> str | None:
    if intent is None:
        # "what is the slope of y = 3x + 2 and y = 2x + 3" is not solved (the
        # lines' crossing point is not their slope), but "graph it" still
        # draws the lines it names.
        named = _named_functions(text)
        if 1 <= len(named) <= 2:
            return " and ".join(named)
        # A bare `x^2` asks nothing, so "plot it" next is the question.
        return _bare_function_of_x(text)
    if intent.kind == "graph" and intent.expr and _is_plottable_expr(intent.expr):
        return intent.expr
    if intent.kind == "graph_pair" and intent.expr and intent.expr2:
        if _is_plottable_expr(intent.expr) and _is_plottable_expr(intent.expr2):
            return f"{intent.expr} and {intent.expr2}"
    if intent.kind == "vertical" and intent.point_x is not None:
        return f"x={intent.point_x:g}"
    if intent.kind == "equation" and intent.lhs and intent.rhs:
        if _is_plottable_expr(intent.lhs) or _is_plottable_expr(intent.rhs):
            return f"{intent.lhs}={intent.rhs}"
    if intent.kind not in {"calculus", "system"}:
        return None
    # A system's two lines first: each equation solved for y, never a "y = …" read off one
    # side of it.
    equations = intent.system_equations or []
    if intent.kind == "system" and len(equations) == 2:
        from app.modules.math.tools.extractors.graph import _solve_for_y_as_function_of_x

        lines = [_solve_for_y_as_function_of_x(f"{lhs}={rhs}") for lhs, rhs in equations]
        # Each a curve of x alone: "where do y = 2x + 1 and y = -x + 4 intersect" read "do y"
        # as a side, and its line (2x + 1)/(d·o) drew nothing; the named lines answer then.
        if all(line and _function_of_x(line) for line in lines):
            return " and ".join(line for line in lines if line)
    # A derivative or a slope question about named lines: graph those lines.
    named = _named_functions(text)
    edges = _region_edges(intent)
    if edges and _each_one_of(named, edges):
        # An area between two curves draws both, each named or not: "between y = x^2 and
        # y = 2x from x=0 to x=2" names y = x^2 alone ("2x from x=0 …" is no formula).
        return " and ".join(edges)
    if 1 <= len(named) <= 2:
        return " and ".join(named)
    if intent.kind == "calculus" and intent.expr and _function_of_x(intent.expr):
        return intent.expr
    return None


def resolve_graph_followup(text: str, prior_user_messages: list[str] | None) -> tuple[str, bool]:
    """Rewrite ``graph it`` from a prior equation.

    Returns ``(content, skip_math)``. ``skip_math`` is True only when this
    *is* a pronoun follow-up with no plottable prior — caller must not stamp
    *Couldn't verify* (``graph_expr("it")`` looks like math and used to).
    """
    if not is_graph_followup(text):
        return text, False
    found = _drawn_problem(prior_user_messages)
    if found is not None:
        return found[0], False
    # Data and no function ("Here are my exam marks: math 85, physics 78", then "graph it")
    # asks for a chart of it, which the chart contract draws; asking for a function to
    # graph was the reply (2026-10-24).
    if any(_holds_data(prior) for prior in prior_user_messages or []):
        return text, False
    return text, True


def _drawn_problem(
    prior_user_messages: Sequence[str] | None,
) -> tuple[str, MathIntent | None, bool] | None:
    """What "graph it" draws: the last earlier line that draws anything, as its drawing,
    with that line's reading, and whether it is the last earlier line of all."""
    priors = list(prior_user_messages or [])
    for back, prior in enumerate(reversed(priors)):
        intent = extract_math_intent(prior)
        drawn = _graph_of(prior, intent)
        if drawn:
            return drawn, intent, back == 0
    return None


def _region_edges(intent: MathIntent | None) -> list[str] | None:
    """The two curves an area between curves reads, each a curve of x; None for any other
    reading, and for a curve and the x-axis, which is no curve to draw."""
    if intent is None or intent.school_op != "area_between_curves":
        return None
    edges = [intent.expr or "", intent.expr2 or ""]
    if not all(edges) or edges[1] == "0" or not all(_function_of_x(e) for e in edges):
        return None
    return edges


# An integral's limit that is no place on a graph.
_ENDLESS = re.compile(r"oo|inf|\u221e", re.IGNORECASE)


def area_of(intent: MathIntent | None) -> GraphArea | None:
    """The area a reading asks, between two edges and two limits: a definite integral of a
    function of x (its curve and the x-axis), or an area between bounds (its two edges).
    None for anything else: an indefinite integral, a limit at infinity, a double
    integral, an average value, an arc length or a volume."""
    if intent is None or intent.kind != "calculus" or intent.variable2 is not None:
        return None
    start, end = intent.integral_lower, intent.integral_upper
    if (intent.variable or "x") != "x" or not (intent.expr and start and end):
        return None
    if _ENDLESS.search(start) or _ENDLESS.search(end):
        return None
    if intent.school_op == "area_between_curves" and intent.expr2:
        return GraphArea(curve=intent.expr, other=intent.expr2, start=start, end=end)
    if intent.operation == "integrate" and intent.school_op is None:
        return GraphArea(curve=intent.expr, start=start, end=end)
    return None


def drawn_area(
    content: str, prior_user_messages: Sequence[str] | None, *, rewritten: bool
) -> GraphArea | None:
    """The area a drawing of an earlier problem shades: the area that problem asked, as the
    server read it, never one a reply writes. ``content`` is what maths reads: "graph it"
    itself, which draws the last earlier line that draws anything; or, ``rewritten``, a
    follow-up's drawing of the problem a model read as "it" (``drawing_of``), the one line
    ``prior_user_messages`` then holds. The drawn problem must be the last earlier line.
    Any other line, "graph y = 3x^2" typed after the integral included, shades nothing."""
    asked = is_graph_followup(content)
    if not asked and not rewritten:
        return None
    found = _drawn_problem(prior_user_messages)
    if found is None:
        return None
    drawn, intent, last = found
    # Only the line just asked: after "integrate x^2 from 0 to 2" and "what about from 1 to
    # 3?" (the model's to answer), the area 0 to 2 is no longer the one in question.
    if not last or not (asked or drawn == content):
        return None
    return area_of(intent)


def with_area(intent: MathIntent, area: GraphArea | None) -> MathIntent:
    """The graph reading of a drawing, carrying the area it shades: only when the curves it
    draws are the area's edges, every one. "the slope of y = 3x + 1 and the area under
    y = x^2 from 0 to 2" draws y = 3x + 1, and "Given y = x^2 and y = 2x, integrate x^2 from
    0 to 2" draws both curves: neither is the area's picture, and each keeps its graph."""
    if area is None or intent.kind not in {"graph", "graph_pair"}:
        return intent
    drawn = [intent.expr, intent.expr2] if intent.kind == "graph_pair" else [intent.expr]
    if any(curve is None for curve in drawn):
        return intent
    # The x-axis is no curve of the area's: "between y = x^2 - 4 and y = 0" draws y = 0.
    curves = [str(curve) for curve in drawn if not _each_one_of([str(curve)], ["0"])]
    edges = [area.curve] if area.other == "0" else [area.curve, area.other]
    if len(curves) != len(edges) or not _each_one_of(curves, edges):
        return intent
    if not _each_one_of(edges, curves):
        return intent
    return intent.model_copy(update={"graph_area": area})


def _each_one_of(curves: Sequence[str], among: Sequence[str]) -> bool:
    """Every one of ``curves`` is one of ``among``, as curves of x (SymPy's equality)."""
    from app.modules.math.solve.parse import parse_expression
    from app.modules.math.tool_check import same_value

    with sympy_decline() as declined:
        ours = [parse_expression(curve, ["x"]) for curve in curves]
        theirs = [parse_expression(curve, ["x"]) for curve in among]
        matched = all(any(same_value(a, b) for b in theirs) for a in ours)
    return not declined and matched
