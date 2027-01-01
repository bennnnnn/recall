"""Complete plot comparisons from the question's data in the SymPy worker."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from sympy import Symbol

from app.modules.math.drawing.plot_formula_text import as_written
from app.modules.math.drawing.plot_items import MAX_PLOT_CURVES
from app.modules.math.drawing.plot_question import (
    TASK_CLAUSES,
    Clause,
    Domain,
    PlotQuestion,
    Written,
    read_plot_question,
)
from app.modules.math.drawing.plot_reading import Condition, number, plain
from app.modules.math.drawing.plot_x import intervals
from app.modules.math.solve.school_ops import taylor_terms

_X = Symbol("x")
_SCALAR = re.compile(r"[+\-]?\s*(?:\d{1,12}(?:\.\d{1,12})?|\.\d{1,12}|pi|π)(?:\s*/\s*\d{1,12})?")
_SEPARATOR = re.compile(r"\s*(?:,\s*(?:and\s+)?|\band\s+)", re.I)


def _parameters(text: str, letter: str) -> list[Any]:
    """A single explicit list of scalar assignments in the order given."""
    starts = list(re.finditer(rf"\b{re.escape(letter)}\s*(?:=|∈)\s*", text))
    if len(starts) != 1:
        return []
    tail = text[starts[0].end() :]
    close = {"{": "}", "[": "]"}.get(tail[:1])
    position = int(close is not None)
    values: list[Any] = []
    while match := _SCALAR.match(tail, position):
        if len(values) >= MAX_PLOT_CURVES:
            return []
        value = number(match[0])
        if value is None or not value.is_finite or not value.is_real:
            return []
        values.append(value)
        position = match.end()
        separator = _SEPARATOR.match(tail, position)
        if not separator or not _SCALAR.match(tail, separator.end()):
            break
        position = separator.end()
    rest = tail[position:].lstrip()
    if close and not rest.startswith(close):
        return []
    if (
        not close
        and rest
        and not re.match(r"^(?:[.;?!]|(?:on|over|for|with|and|in|from)\b)", rest, re.I)
    ):
        return []
    return list(dict.fromkeys(values))


def _substitute_raw(expr: Any, parameter: Any, value: Any) -> Any:
    """Keep the original operations so substitution cannot cancel a denominator."""
    if expr is None or parameter not in expr.free_symbols:
        return expr
    if expr == parameter:
        return value
    args = (_substitute_raw(arg, parameter, value) for arg in expr.args)
    return expr.func(*args, evaluate=False)


def _family(text: str, formula: Written) -> list[Written]:
    # One letter beside x, or alone: "y = a for a = 1, 2, 3" is three horizontal lines.
    parameters = formula.expr.free_symbols - {_X}
    if len(parameters) != 1:
        return []
    (parameter,) = parameters
    values = _parameters(text, str(parameter))
    if len(values) < 2:
        return []
    members = []
    for value in values:
        expr = formula.expr.subs(parameter, value)
        if expr.is_finite is False or expr.is_real is False:
            return []
        raw = _substitute_raw(formula.raw, parameter, value)
        members.append(Written("y", expr, True, raw))
    return members


def _series(text: str) -> list[Written]:
    from app.modules.math.tools.school.calculus import series_for_plot

    request = series_for_plot(text)
    if not request or not request.expr or not request.taylor_n or not request.limit_point:
        return []
    source, x, centre, terms = taylor_terms(
        request.expr,
        "x",
        request.limit_point,
        request.taylor_n,
        nonzero_terms=request.combo_n,
    )
    polynomial = terms.subs(x, x - centre)
    # The function keeps the holes it is written with; its polynomial has none.
    raw = as_written(request.expr, source)
    return [Written("y", source, True, raw), Written("y", polynomial, True)]


# An instruction about a part of the picture: its interval is that part's, and the curves go
# on past it ("Shade between the curves from x = 0 to x = 2").
_PART_TASK = re.compile(r"\b(?:shad\w*|areas?|regions?|integra\w*|average|rectangles?)\b", re.I)


def _without_tasks(text: str) -> str:
    clauses = (c for s in re.split(r"(?<=[.;?!])\s+", text) for c in TASK_CLAUSES.split(s))
    return " ".join(c for c in clauses if not _PART_TASK.search(c))


def comparison_curves(text: str, question: PlotQuestion) -> tuple[PlotQuestion, list[Written]]:
    """Extend the checked formulas. The ordinary plot checker still owns
    endpoints, labels, deduplication, sampling, and the plot size limit."""
    try:
        source = plain(text)
        # The family is its own message's one formula: an older graph's is none of it.
        own_formulas = read_plot_question((text,)).formulas
        written = {w.expr: w for w in reversed(own_formulas) if w.defines}
        original = next(iter(written.values())) if len(written) == 1 else None
        members = _family(source, original) if original is not None else []
        own = None
        if members and original is not None:
            own = question.domain_of(original.expr)
        else:
            members = _series(source)
        if not members:
            return question, []
        # Domains are looked up by expression, including coincident family members.
        members = list({w.expr: w for w in members}.values())
        clauses = question.clauses
        spans = {i for i in intervals(_without_tasks(source), frozenset("x")) if i.of in ("", "x")}
        if len(spans) > 1:
            return question, []
        if own:
            domains = tuple(replace(own, formula=w.expr) for w in members)
            clauses += (Clause((), (), (), domains),)
        elif spans:
            (span,) = spans
            bounds = (
                Condition(">=" if span.low_closed else ">", span.low),
                Condition("<=" if span.high_closed else "<", span.high),
            )
            domains = tuple(
                Domain(w.expr, bounds, True) for w in members if not question.domain_of(w.expr)
            )
            clauses += (Clause((), (), (), domains),)
        return replace(question, formulas=(*members, *question.formulas), clauses=clauses), members
    except (ArithmeticError, ValueError, TypeError, NotImplementedError):
        # A failed expansion must not discard a valid described source curve.
        return question, []
