"""Complete plot comparisons from the question's data in the SymPy worker."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from sympy import Symbol

from app.modules.math.drawing.plot_items import MAX_PLOT_CURVES
from app.modules.math.drawing.plot_question import Clause, Domain, PlotQuestion, Written
from app.modules.math.drawing.plot_reading import Condition, number, plain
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


def _family(text: str, question: PlotQuestion) -> list[Written]:
    definitions = {w.expr: w for w in reversed(question.formulas) if w.defines}
    if len(definitions) != 1:
        return []
    (formula,) = definitions.values()
    symbols = formula.expr.free_symbols
    if _X not in symbols or len(symbols) != 2:
        return []
    (parameter,) = symbols - {_X}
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
    return [Written("y", source, True), Written("y", polynomial, True)]


def comparison_curves(text: str, question: PlotQuestion) -> tuple[PlotQuestion, list[Written]]:
    """Extend the checked formulas. The ordinary plot checker still owns
    endpoints, labels, deduplication, sampling, and the plot size limit."""
    try:
        source = plain(text)
        members = _family(source, question)
        own = None
        if members:
            original = next(w for w in question.formulas if w.defines)
            own = question.domain_of(original.expr)
        else:
            members = _series(source)
        if not members:
            return question, []
        # Domains are looked up by expression, including coincident family members.
        members = list({w.expr: w for w in members}.values())
        clauses = question.clauses
        intervals = {i for i in question.intervals if i.of in ("", "x")}
        if len(intervals) > 1:
            return question, []
        if own:
            domains = tuple(replace(own, formula=w.expr) for w in members)
            clauses += (Clause((), (), (), domains),)
        elif intervals:
            (span,) = intervals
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
