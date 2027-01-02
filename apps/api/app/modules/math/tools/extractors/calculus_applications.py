"""Intent extraction for area between curves, arc length, and volume.

Strict on purpose. These questions were refused outright at the funnel after an
area question was answered with its curves' *intersection points*; a partial
parse here would reopen exactly that hole, because a verified block tells the
model not to recompute. Every operand — both curves, both bounds, the axis —
has to be explicit or the request falls through unclaimed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.math.schemas import MathIntent
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.tools.expr_rewrite import _normalize_latex_expr, math_expr_or_none
from app.modules.math.tools.function_def import peel_function_definition
from app.modules.math.tools.request_text import strip_trailing_filler
from app.services.text.glyphs import fold_operator_glyphs

# A bound may be a number, a fraction, pi, or e — the values school questions
# actually use ("7π/4", "1/e", "e^2" included). Anything else is left unclaimed rather
# than guessed at.
# Ordered longest-first, and closed with a lookahead, because a *partial* bound
# match silently shortens the interval instead of failing. "from 0 to 2*pi"
# matched just the "2" and answered the area on [0, 2] as though it were the
# area on [0, 2*pi] - a wrong number that looks entirely plausible.
_BOUND = (
    r"[-+]?(?:"
    r"\d+(?:\.\d+)?\s*(?:\*\s*)?(?:pi|π)\s*/\s*\d+(?:\.\d+)?"
    r"|\d+(?:\.\d+)?\s*\*\s*(?:pi|π|e)"
    r"|\d+(?:\.\d+)?\s*(?:pi|π)"
    r"|(?:pi|π|e)\s*/\s*\d+(?:\.\d+)?"
    r"|\d+(?:\.\d+)?\s*/\s*(?:pi|π|e)"
    r"|e\s*\^\s*\d+"
    r"|\d+(?:\.\d+)?\s*/\s*\d+(?:\.\d+)?"
    r"|pi|π|e"
    r"|\d+(?:\.\d+)?|\.\d+"
    # Reject a partial bound (``3`` from ``3.5``, ``7π`` from ``7π/4``, ``e`` from
    # ``e^2``, ``1`` from ``1 / e²`` or ``1 + √2``: an operator, root or constant after
    # spaces too, Gemini on #2481), but allow the ordinary sentence-ending period after a
    # complete bound (``to x=3.``).
    r")(?![\w*/^√π]|\.\d|\s*[-+*/^√π·\u00d7]|\s*(?:pi|e)\b)"
)
# Where a bound may start: never inside an expression ("e" of "1 + e", "2" of "√2").
_BOUND_START = r"(?<![\w.^/*+\-√π·\u00d7])(?<![+\-*/^√·\u00d7]\s)"
_FROM_TO_RE = re.compile(
    rf"\bfrom\s+(?:x\s*=\s*)?({_BOUND})\s+to\s+(?:x\s*=\s*)?({_BOUND})\b", re.IGNORECASE
)
_ON_INTERVAL_RE = re.compile(
    rf"\b(?:on|over|in)\s+(?:the\s+interval\s+)?\[\s*({_BOUND})\s*,\s*({_BOUND})\s*\]",
    re.IGNORECASE,
)
_BETWEEN_BOUNDS_RE = re.compile(
    rf"\bbetween\s+(?:x\s*=\s*)?({_BOUND})\s+and\s+(?:x\s*=\s*)?({_BOUND})\b", re.IGNORECASE
)
# A chain starts where a number does, never inside one: tried from every digit of a long
# run of digits, the search was quadratic (review of #2481, 2026-11-16).
_CHAIN_BOUNDS_RE = re.compile(
    rf"{_BOUND_START}({_BOUND})\s*(?:<=|≤|<)\s*x\s*(?:<=|≤|<)\s*({_BOUND})", re.IGNORECASE
)
# "the x-axis and the lines x = -1/2 and x = 3": the vertical lines that close the region.
_LINES_BOUNDS_RE = re.compile(
    rf"(?:\band\s+)?\bthe\s+lines\s+x\s*=\s*({_BOUND})\s+and\s+x\s*=\s*({_BOUND})\b",
    re.IGNORECASE,
)
# An interval the question states, whatever its bounds are written in: "from x = 1/e to",
# "from 0 to", "on [", "in the interval (", and "between …" below: read
# strictly by ``_bounds`` or not at all, never replaced by where the curves meet.
_STATED_INTERVAL_RE = re.compile(
    r"\bfrom\s+(?:x\s*=\s*)?\S+\s+to\b|"
    r"\b(?:on|over|in)\s+(?:the\s+interval\s+)?[\[(]|(?:<=|≤|<)\s*x\s*(?:<=|≤|<)",
    re.IGNORECASE,
)
# "between x = √2 and", "between ln 2 and", "between 2x and": an interval when its first
# bound is x = …, or holds no x (2x and sin x are curves: "the area between 2x and x^2").
_BETWEEN_RE = re.compile(
    r"\bbetween\s+(?P<named>x\s*=\s*)?"
    r"(?P<bound>(?:[^,;?!.\s]|\.(?=\d)|\s(?!and\b)){1,30}?)\s+and\b",
    re.IGNORECASE,
)
_VARIABLE_X = re.compile(r"(?<![a-z])x(?![a-z])", re.IGNORECASE)
# One edge of a region that is a vertical line ("the line x = 2", "x = 0"): a bound.
_VERTICAL_LINE = re.compile(r"(?:the\s+)?(?:vertical\s+)?(?:lines?\s+)?x\s*=\s*[^=xy]+", re.I)
# Its value, when it is one bound read whole.
_VERTICAL_VALUE = re.compile(
    rf"(?:the\s+)?(?:vertical\s+)?(?:lines?\s+)?x\s*=\s*({_BOUND})\s*", re.IGNORECASE
)
# The word that joins the region to its interval: "y = 4 for 0 <= x <= 1".
# Blanks from where their run opens (quadratic from each of a long run, the regex scan of
# 2026-12-14).
_TRAILING_CONNECTOR = re.compile(r"(?<!\s)\s+(?:for|when|where|with)\s*$", re.IGNORECASE)
# What bounds a region further, written after its interval: a relation, or a word that says
# on which side of something it lies. The readers hold two curves and one interval.
_ANOTHER_EDGE = re.compile(
    r"[=<>≤≥]|\b(?:above|below|under|beneath|over|outside|inside|within|left|right|"
    r"quadrant|axis|line|except|excluding|without(?!\s+(?:using\s+)?an?\s+calculator))\b",
    re.IGNORECASE,
)
# The same said before the region: "Above y = 1, shade the region …". Not "the figure below".
_EDGE_BEFORE = re.compile(
    r"[<>≤≥]|\b(?:above|below|under|beneath|outside|inside|within|(?:left|right)\s+of)\s+"
    r"(?:the\s+)?(?:(?:horizontal|vertical)\s+)?(?:lines?|curves?|circles?|parabolas?|[xy])\b",
    re.IGNORECASE,
)
_QUADRANT = re.compile(r"\bquadrant\b", re.IGNORECASE)
# "… from x = 0 to x = 2 and above the x-axis": the area under a curve ends there anyway,
# while the curve is above it (``_dips_below``).
_ON_THE_AXIS = re.compile(r"\b(?:above\s+)?the\s+x[- ]axis\b", re.IGNORECASE)
# Where one edge of a region ends and the next starts: a comma, "and", or both.
# Blanks read from where their run opens (quadratic from each blank of a long run, the regex
# scan of 2026-12-14).
_EDGE_BREAK = re.compile(
    r"(?:(?<!\s)\s*|(?<=\s)(?!\s)),\s*(?:and\s+)?|(?<!\s)\s+and\s+", re.IGNORECASE
)


def _clean(raw: str) -> str | None:
    text = peel_function_definition(strip_trailing_filler(raw.strip(" ,;")))
    while text and text[-1] in ".?!":
        text = text[:-1].rstrip()
    return math_expr_or_none(_normalize_latex_expr(text))


def _interval(cleaned: str, after: int = 0, before: int | None = None) -> re.Match[str] | None:
    """The first interval stated at or after ``after`` (and ending by ``before``).

    A minus typed as the minus sign (U+2212) or a dash is a minus: "from x = -4 to x = 3"
    is [-4, 3] in any of them (2026-11-16: the sign's form left the question unread, and
    the reply answered the area between the roots). The glyph table maps one character to
    one, so positions stay.
    """
    folded = fold_operator_glyphs(cleaned)
    found = [
        match
        for pattern in (
            _FROM_TO_RE,
            _ON_INTERVAL_RE,
            _BETWEEN_BOUNDS_RE,
            _CHAIN_BOUNDS_RE,
            _LINES_BOUNDS_RE,
        )
        if (match := pattern.search(folded, after, len(folded) if before is None else before))
        is not None
    ]
    return min(found, key=lambda match: match.start(), default=None)


def _bounds(cleaned: str, after: int = 0, before: int | None = None) -> tuple[str, str, int] | None:
    """That interval's bounds, and where it starts."""
    match = _interval(cleaned, after, before)
    if match is None:
        return None
    return (
        match.group(1).replace("π", "pi"),
        match.group(2).replace("π", "pi"),
        match.start(),
    )


# "the area of the region bounded by", "the area enclosed between": the region is the area's.
_OF_REGION = r"(?:of\s+the\s+region\s+)?"
_BOUNDARY = r"(?:between|enclosed\s+(?:by|between)|bounded\s+by)"
# "region R enclosed by", "region that is bounded by".
_REGION_LEAD = re.compile(
    rf"\bregion\s+(?:\(?[a-z]\)?,?\s+)?(?:(?:that|which)\s+)?(?:is\s+)?(?P<relation>{_BOUNDARY})\s+",
    re.I,
)
_MEASURE = re.compile(r"\b(?:area|volume|arc\s+length)\b", re.I)
_AREA_REQUEST = re.compile(
    r"(?:[.;?!,]\s*|(?<!\s)\s+)(?:(?:and|then|and then)\s+)?"
    r"(?:find|calculate|compute|determine|what\s+is|give|work\s+out)\s+"
    r"(?:(?:its|the|this|that|the\s+shaded)\s+)?area"
    r"(?:\s+of\s+(?:the\s+)?(?:shaded\s+)?region)?[.?!]*\s*$",
    re.I,
)


def region_measure_follows(text: str) -> bool:
    """A requested measure after the boundary still rules out a system-only answer."""
    lead = _REGION_LEAD.search(text)
    return lead is not None and _MEASURE.search(text, lead.end()) is not None


def bind_region_area(text: str) -> str:
    """Bind a trailing area request to a single description of the region.

    Reuse the ordinary reader with all boundary conditions intact. Never drop
    an extra condition, a second setup, or a new sentence between the two.
    """
    lead = _REGION_LEAD.search(text)
    if not lead or not (ask := _AREA_REQUEST.search(text, lead.end())):
        return text
    edges = text[lead.end() : ask.start()].rstrip(" ,")
    if _SENTENCE_END.search(edges) or _REGION_LEAD.search(edges) or ";" in edges:
        return text
    return f"{text[: lead.start()]}area {lead['relation']} {edges}"


_AREA_BETWEEN_RE = re.compile(
    rf"\barea\s+{_OF_REGION}{_BOUNDARY}\s+",
    re.IGNORECASE,
)
# What names a curve before its formula: "the graph of", "the curves", "the line".
_CURVE_NAME = re.compile(r"^(?:the\s+)?(?:graphs?|curves?|lines?)\s+(?:of\s+)?", re.IGNORECASE)
# A sentence's end: a stop and a space ("… = 3x. Show the curves"), not a decimal point.
_SENTENCE_END = re.compile(r"[.?!](?=\s|$)")


def _curve(raw: str) -> str | None:
    """One curve of a region, as an expression in x; the x-axis is y = 0."""
    named = _CURVE_NAME.sub("", raw.strip())
    if re.fullmatch(r"(?:the\s+)?x[- ]axis", named.strip(), re.IGNORECASE):
        return "0"
    return _clean(named)


def _lead_sentence(cleaned: str, lead: re.Match[str]) -> tuple[int, int]:
    """Where the sentence that asks the area starts and ends. Its interval is the area's;
    one in another sentence is a picture's or another question's ("… and g(x) = 3x. Draw
    the graph from x = -5 to x = 3." integrated over [-5, 3], 109/3 for 125/6)."""
    start = max(
        (stop.end() for stop in _SENTENCE_END.finditer(cleaned, 0, lead.start())), default=0
    )
    stop = _SENTENCE_END.search(cleaned, lead.end())
    return start, stop.start() if stop is not None else len(cleaned)


def area_question_region(cleaned: str) -> tuple[str, str, str, str] | None:
    """The region an area question asks, as the area readers read it: its two curves (the
    x-axis is 0) and its own bounds. None when the readers do not read one whole ("the
    area under y = x^2 + 1 and above y = x": no reader takes both)."""
    between = area_region(cleaned) if _AREA_BETWEEN_RE.search(cleaned) is not None else None
    if between is not None:
        return between
    under = _extract_area_under_intent(cleaned)
    if under is None or under.expr is None or under.expr2 is None:
        return None
    if under.integral_lower is None or under.integral_upper is None:
        return None
    return under.expr, under.expr2, under.integral_lower, under.integral_upper


@dataclass(frozen=True)
class _Region:
    """The two curves of an area question, the interval its sentence states, and whether
    the sentence states one at all (in a form ``_bounds`` may not read, or as a line)."""

    first: str
    second: str
    interval: tuple[str, str, int] | None
    stated: bool
    # The vertical lines among its edges ("…, y = 0, and x = 2"), and whether one of them
    # had a value not read whole.
    lines: tuple[str, ...] = ()
    unread_line: bool = False


def _bounded_further(
    text: str, sentence: tuple[int, int], lead: re.Match[str], axis: bool = False
) -> bool:
    """The sentence cuts the region down after its interval ("… for 0 <= x <= 2 and above
    y = 1"), before it is named ("Above y = 1, …"), or to a quadrant: a smaller region than
    its curves and interval say. ``axis``: the region stands on the x-axis, so naming that
    again cuts nothing."""
    start, stop = sentence
    lead_end = lead.end()
    if _QUADRANT.search(text, start, stop) is not None:
        return True
    stated = _interval(text, start, lead.start())
    opening = text[start : lead.start()]
    if stated is not None:
        opening = f"{text[start : stated.start()]} {text[stated.end() : lead.start()]}"
    if _EDGE_BEFORE.search(_ON_THE_AXIS.sub("", opening) if axis else opening) is not None:
        return True
    interval = _interval(text, lead_end, stop)
    if interval is None:
        return False
    rest = text[interval.end() : stop]
    return _ANOTHER_EDGE.search(_ON_THE_AXIS.sub("", rest) if axis else rest) is not None


def _states_interval(text: str, start: int, stop: int, lead: re.Match[str]) -> bool:
    """The sentence states an interval outside the area's own "area between"."""
    folded = fold_operator_glyphs(text)
    for low, high in ((start, lead.start()), (lead.end(), stop)):
        if _STATED_INTERVAL_RE.search(folded, low, high):
            return True
        for between in _BETWEEN_RE.finditer(folded, low, high):
            if between.group("named") or not _VARIABLE_X.search(between.group("bound")):
                return True
    return False


def _area_between(cleaned: str) -> _Region | None:
    cleaned = bind_region_area(cleaned)
    lead = _AREA_BETWEEN_RE.search(cleaned)
    if lead is None:
        return None
    start, stop = _lead_sentence(cleaned, lead)
    after = _bounds(cleaned, lead.end(), stop)
    if _bounded_further(cleaned, (start, stop), lead):
        return None
    # An interval the sentence states before the area ("From 0 to 1, find the area …") is
    # the area's too (Gemini on #2481: 32/3 from the meeting points for 11/3).
    interval = after or _bounds(cleaned, start, lead.start())
    end = after[2] if after is not None else stop
    body = _CURVE_NAME.sub(
        "", _TRAILING_CONNECTOR.sub("", cleaned[lead.end() : end]).strip(" ,;.?!")
    )
    # "y = x^2 + 1, y = x, and the line x = 2": edges listed with commas or "and"; a
    # vertical line among them is a bound, not a curve (Gemini on #2481).
    edges = [edge.strip() for edge in _EDGE_BREAK.split(body) if edge.strip()]
    curves = [edge for edge in edges if not _VERTICAL_LINE.fullmatch(edge)]
    if len(curves) != 2:
        return None
    first, second = _curve(curves[0]), _curve(curves[1])
    if first is None or second is None:
        return None
    values = [_VERTICAL_VALUE.fullmatch(edge) for edge in edges if edge not in curves]
    lines = tuple(value.group(1).replace("π", "pi") for value in values if value is not None)
    stated = _states_interval(cleaned, start, stop, lead)
    return _Region(first, second, interval, stated, lines, len(lines) != len(values))


def area_region(cleaned: str) -> tuple[str, str, str, str] | None:
    """The two curves an area question names and the region's own bounds, from its
    prepared text (``match.prepare``): the interval it states, or where the curves meet
    when it states none. None when it names no two curves, or states an interval it does
    not read."""
    region = _area_between(cleaned)
    bounds = None if region is None else _region_bounds(region)
    if region is None or bounds is None:
        return None
    return region.first, region.second, bounds[0], bounds[1]


def _region_bounds(region: _Region) -> tuple[str, str] | None:
    """Where the region runs: its stated interval, its vertical lines, or where its curves
    meet. A line that disagrees with the interval, or is left over unread, closes no
    region the reader knows (Gemini on #2481)."""
    if region.unread_line:
        return None
    if region.interval is not None:
        low, high, _ = region.interval
        if not set(region.lines) <= {low, high} and not _same_points(region.lines, (low, high)):
            return None  # "…, and the line x = 1 from x = 0 to x = 3"
        return low, high
    # The stated interval wins: one its sentence writes in a form the bounds do not read
    # ("from x = 1/e² to …", "between x = √2 and …") is never replaced by where the
    # curves meet.
    if region.stated:
        return None
    if region.lines:
        return _bounds_by_lines(region)
    # No interval stated: the region the curves enclose runs between where they meet.
    return _meeting_points(region.first, region.second)


def _values(points: tuple[str, ...]) -> list[float] | None:
    from app.modules.math import solve as math_solve

    with sympy_decline() as declined:
        values = [float(math_solve.parse_expression(point, [], real=True)) for point in points]
    return None if declined else values


def _same_points(lines: tuple[str, ...], ends: tuple[str, str]) -> bool:
    """Every line is one of the interval's ends, however each is written (π/2, pi/2)."""
    found, edges = _values(lines), _values(ends)
    if found is None or edges is None:
        return False
    return all(any(abs(line - end) < 1e-9 for end in edges) for line in found)


def _bounds_by_lines(region: _Region) -> tuple[str, str] | None:
    """Two lines bound the region between them; one line and the curves' crossings bound
    it from the nearest crossing to the line, when every crossing is on one side of it:
    "bounded by y = x^2, y = 0, and x = 2" runs from 0 to 2."""
    found = _values(region.lines)
    if found is None or len(found) > 2:
        return None
    if len(found) == 2:
        if found[0] == found[1]:
            return None
        ordered = sorted(zip(found, region.lines, strict=True))
        return ordered[0][1], ordered[1][1]
    line, value = region.lines[0], found[0]
    crossings = _crossings(region.first, region.second)
    if not crossings:
        return None
    if all(point < value for point, _ in crossings):
        return max(crossings)[1], line
    if all(point > value for point, _ in crossings):
        return line, min(crossings)[1]
    return None


def _crossings(first: str, second: str) -> list[tuple[float, str]] | None:
    """Every real point where the curves meet, by value; None when not a finite set."""
    from sympy import Eq, FiniteSet, S, Symbol, solveset, sstr

    from app.modules.math import solve as math_solve

    x = Symbol("x", real=True)
    with sympy_decline() as declined:
        f = math_solve.parse_expression(first, ["x"], real=True)
        g = math_solve.parse_expression(second, ["x"], real=True)
        roots = solveset(Eq(f, g), x, domain=S.Reals)
    if declined or not isinstance(roots, FiniteSet):
        return None
    return sorted((float(root), sstr(root)) for root in roots if root.is_real)


def _extract_area_between_intent(cleaned: str) -> MathIntent | None:
    region = _area_between(cleaned)
    bounds = None if region is None else _region_bounds(region)
    if region is None or bounds is None:
        return None
    interval = region.interval
    low, high = bounds
    return MathIntent(
        kind="calculus",
        operation="solve",
        school_op="area_between_curves",
        expr=region.first,
        expr2=region.second,
        variable="x",
        integral_lower=low,
        integral_upper=high,
        trial_outcome="meeting points" if interval is None else None,
    )


def _meeting_points(first: str, second: str) -> tuple[str, str] | None:
    """The outermost real crossings, when the curves cross at two or more points.

    One crossing (y = x and y = 2x) or infinitely many (y = sin x and y = 0)
    encloses no single region, so the question stays unclaimed.
    """
    from sympy import Eq, FiniteSet, S, Symbol, solveset, sstr

    from app.modules.math import solve as math_solve

    x = Symbol("x", real=True)
    with sympy_decline() as declined:
        f = math_solve.parse_expression(first, ["x"], real=True)
        g = math_solve.parse_expression(second, ["x"], real=True)
        roots = solveset(Eq(f, g), x, domain=S.Reals)
    if declined:
        return None
    if not isinstance(roots, FiniteSet):
        return None
    real = sorted((root for root in roots if root.is_real), key=lambda root: float(root))
    if len(real) < 2:
        return None
    return sstr(real[0]), sstr(real[-1])


# "the area between x = 1 and x = 4 under y = x^2 + 1": its interval before its curve.
_INTERVAL_FIRST = (
    rf"(?P<first>(?:between\s+(?:x\s*=\s*)?{_BOUND}\s+and|from\s+(?:x\s*=\s*)?{_BOUND}\s+to)"
    rf"\s+(?:x\s*=\s*)?{_BOUND}\s+)?"
)
_AREA_UNDER_RE = re.compile(
    rf"\barea\s+{_INTERVAL_FIRST}(?:under|below|beneath)\s+(?:the\s+(?:curve|graph)\s+(?:of\s+)?)?"
    rf"|\barea\s+{_OF_REGION}(?:bounded|enclosed)\s+by\s+(?:the\s+(?:curve|graph)\s+(?:of\s+)?)?",
    re.IGNORECASE,
)
_X_AXIS_RE = re.compile(r",?\s*(?:and\s+)?the\s+x[- ]axis\b,?", re.IGNORECASE)


_ABOVE_THE_AXIS = re.compile(r"\babove\s+the\s+x[- ]axis\b", re.IGNORECASE)


def _dips_below(curve: str, low: str, high: str) -> bool:
    """The curve goes under the x-axis between the bounds, or can't be read there: "above the
    x-axis" then leaves a part of the area out."""
    from app.modules.math import solve as math_solve

    ends = _values((low, high))
    if ends is None:
        return True
    with sympy_decline() as declined:
        expr = math_solve.parse_expression(curve, ["x"], real=True)
        (x,) = expr.free_symbols or (None,)
        steps = [ends[0] + (ends[1] - ends[0]) * k / 64 for k in range(65)] if x else [0.0]
        heights = [float(expr.subs(x, at) if x else expr) for at in steps]
    return bool(declined) or min(heights) < -1e-9


def _extract_area_under_intent(cleaned: str) -> MathIntent | None:
    """``area under y = x^2 between x = 1 and x = 2``: the area between the curve and y = 0.

    The area-between solver already takes the curve's absolute value, so a
    stretch below the x-axis counts as area, not as a negative.
    """
    lead = _AREA_UNDER_RE.search(cleaned)
    if lead is None:
        return None
    start, stop = _lead_sentence(cleaned, lead)
    after = _bounds(cleaned, lead.end(), stop)
    if lead.group("first") and (after is not None or _bounds(cleaned, start, lead.start())):
        return None  # two intervals ("From 0 to 1, … between x=2 and x=3 under"): no one region
    if _bounded_further(cleaned, (start, stop), lead, axis=True):
        return None
    # An interval before the area ("From 0 to 1, find the area under …") or inside its
    # lead ("the area between x = 1 and x = 4 under …").
    interval = after or _bounds(cleaned, start, lead.end())
    if interval is None:
        return None
    low, high, _ = interval
    end = after[2] if after is not None else stop
    body = _TRAILING_CONNECTOR.sub("", _X_AXIS_RE.sub("", cleaned[lead.end() : end])).strip(
        " ,;.?!"
    )
    if len([edge for edge in _EDGE_BREAK.split(body) if edge.strip()]) > 1:
        return None  # two curves ("bounded by y = x^2 and y = 4"): the area between them
    curve = _clean(body)
    if curve is None or "=" in curve:
        return None
    if _ABOVE_THE_AXIS.search(cleaned, start, stop) and _dips_below(curve, low, high):
        return None
    return MathIntent(
        kind="calculus",
        operation="solve",
        school_op="area_between_curves",
        expr=curve,
        expr2="0",
        variable="x",
        integral_lower=low,
        integral_upper=high,
    )


def _extract_arc_length_intent(cleaned: str) -> MathIntent | None:
    lower = cleaned.lower()
    at = lower.find("arc length")
    if at == -1:
        return None
    interval = _bounds(cleaned)
    if interval is None:
        return None
    low, high, bounds_at = interval
    if bounds_at <= at:
        return None

    body = cleaned[at + len("arc length") : bounds_at].strip(" ,;")
    body = re.sub(r"^of\s+", "", body, flags=re.IGNORECASE)
    expr = _clean(body)
    if expr is None:
        return None
    return MathIntent(
        kind="calculus",
        operation="solve",
        school_op="arc_length",
        expr=expr,
        variable="x",
        integral_lower=low,
        integral_upper=high,
    )


_REVOLVE_RE = re.compile(r"\b(?:revolution|revolved|rotated|revolving|rotating)\b", re.IGNORECASE)


def _extract_volume_intent(cleaned: str) -> MathIntent | None:
    lower = cleaned.lower()
    if "volume" not in lower or _REVOLVE_RE.search(cleaned) is None:
        return None
    interval = _bounds(cleaned)
    if interval is None:
        return None
    low, high, bounds_at = interval

    # The axis decides the formula — disks about x, shells about y — so an
    # unnamed axis is refused rather than assumed to be x.
    if re.search(r"\bx[- ]axis\b", lower):
        axis = "x"
    elif re.search(r"\by[- ]axis\b", lower):
        axis = "y"
    else:
        return None

    start = lower.find("of ", lower.find("volume"))
    offset = 3
    if start == -1:
        start = lower.find("when ", lower.find("volume"))
        offset = len("when ")
    if start == -1 or start >= bounds_at:
        return None
    body = cleaned[start + offset : bounds_at].strip(" ,;")
    body = re.sub(
        r"^(?:revolution|the\s+region)\s+(?:of|under|bounded\s+by)\s+",
        "",
        body,
        flags=re.IGNORECASE,
    )
    expr = _clean(body)
    if expr is None:
        return None
    return MathIntent(
        kind="calculus",
        operation="solve",
        school_op=f"volume_revolution_{axis}",
        expr=expr,
        variable="x",
        integral_lower=low,
        integral_upper=high,
    )


def _extract_curve_point_intent(cleaned: str) -> MathIntent | None:
    from app.modules.math.tools.school.curve_points import extract_curve_point_intent

    return extract_curve_point_intent(cleaned)


CALCULUS_APPLICATION_EXTRACTORS = (
    # Tangent/normal lines and stationary points: read as algebra, the curve
    # and the point became a system to solve.
    _extract_curve_point_intent,
    _extract_area_between_intent,
    _extract_area_under_intent,
    _extract_arc_length_intent,
    _extract_volume_intent,
)
