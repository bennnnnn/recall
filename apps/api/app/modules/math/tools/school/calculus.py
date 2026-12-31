"""Taylor, partial, and ODE extractor plus the calculus block extension."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from app.core.config import Settings
from app.modules.math.match.homework_cues import asks_for_a_series
from app.modules.math.ode import solve_ode
from app.modules.math.schemas import MathIntent, declined_reading
from app.modules.math.solve import school_ops as math_school
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.solve.parse import parse_expression
from app.modules.math.tools.canonical import finish_with_answer
from app.modules.turn_reading.derivative_notation import CONSTANT_POINT, point_value
from app.services.solving import VerifiedMathBlock
from app.services.stem.workout import Workout, math_line, note_from_label, render_workout, text_line
from app.services.text.number_text import SIGNED_DECIMAL

_ODE_START_RE = re.compile(r"dy\s*/\s*dx|d\^?2\s*y\s*/\s*dx\^?2|[A-Za-z]'")
_ODE_INITIAL_RE = re.compile(
    rf"\b([A-Za-z])\s*\(\s*({SIGNED_DECIMAL})\s*\)\s*=\s*"
    rf"({SIGNED_DECIMAL})\b"
)


def _ode_equation(cleaned: str) -> str | None:
    """Span from the first derivative mark through the rhs. Linear scan.

    Accepts the bare first-order forms (``dy/dx = 2y``) and the general linear
    ones (``y'' + y = 0``, ``y'' + 3y' + 2y = 0``). Everything between the
    derivative and the ``=`` must be math: ``Find dy/dx if y = x^2`` is a
    derivative ask, not an ODE, and the word ``if`` is what says so.
    """
    from app.modules.math.tools.request_text import strip_trailing_filler

    match = _ODE_START_RE.search(cleaned)
    if match is None:
        return None
    rest = cleaned[match.start() :]
    eq_at = rest.find("=")
    if eq_at == -1:
        return None
    between = rest[:eq_at]
    for token in between.split():
        word = token.strip(".,?!:;()[]").lower()
        if word.isalpha() and len(word) >= 2:
            return None
    return strip_trailing_filler(rest)


_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
_ORDINAL = rf"(?P<nth>\d{{1,2}}(?:st|nd|rd|th)|{'|'.join(_ORDINALS)})[\s-]+(?:order|degree)"
_SERIES_OF = re.compile(
    r"\b(?:taylor|maclaurin|series|polynomial|expansion)\s+(?:of|for)\s+", re.IGNORECASE
)
_COUNTS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_COUNT = rf"\d{{1,2}}|{'|'.join(_COUNTS)}"
_TERMS_BEFORE = re.compile(
    rf"\b(?:first\s+)?({_COUNT})\s+(?:non-?\s?zero\s+)?terms\b", re.IGNORECASE
)
# What may follow the function, each read whole: its centre, its order, its number of terms.
_SERIES_CLAUSE = re.compile(
    r"[\s,]*+(?:and\s+|with\s+)?(?:"
    r"(?:(?:cent(?:ere|re)d\s+)?(?:at|around|about|near)|cent(?:er|re))\s+(?:the\s+point\s+)?"
    rf"(?:x\s*=\s*)?(?P<centre>{CONSTANT_POINT.pattern})(?![\w.]\w)"
    r"|(?:up\s+to\s+|to\s+|through\s+|of\s+)?(?:and\s+including\s+)?(?:the\s+)?"
    r"(?:(?:order|degree)\s+(?:n\s*=\s*)?(?P<order>\d{1,2})"
    rf"|{_ORDINAL}"
    rf"|(?:first\s+)?(?P<terms>{_COUNT})\s+(?:non-?\s?zero\s+)?terms"
    r")|(?:up\s+to|to|through|of)\s+(?:and\s+including\s+)?(?:the\s+)?"
    r"x\s*\^\s*\{?(?P<power>\d{1,2})\}?(?:\s+term)?"
    r"|as\s+far\s+as\s+(?:the\s+)?x\s*\^\s*\{?(?P<far>\d{1,2})\}?(?:\s+term)?"
    r")",
    re.IGNORECASE,
)
_COURTESY = re.compile(
    r"(?:[\s,.?!]+(?:please|pls|plz|for me|thanks|thank you|step[\s-]by[\s-]step|in detail"
    r"|with (?:the |all (?:the )?)?(?:steps|working|work|explanations?)"
    r"|(?:and )?(?:show|give)(?: me)?(?: all)?(?: the| your)? (?:steps|working|work)"
    r"|and explain(?: it| how| why)?))++\Z",
    re.IGNORECASE,
)
_CLAUSE_STARTS = re.compile(
    r"\s*,|\s+(?:at|around|about|near|cent(?:ered|red|er|re)|with|up|to|through|of|as|first|order|degree"
    r"|for|and)\b",
    re.IGNORECASE,
)


def _nth(written: str) -> int:
    digits = re.match(r"\d+", written)
    return int(digits[0]) if digits else _ORDINALS.index(written.lower()) + 1


# What may stand before the name, once its order and its number of terms are taken out.
_ASKS_FOR_IT = re.compile(
    r"(?:[\s,:.]|(?:find|what(?:['\u2019]?s)?|could|would|is|are|the|an?|write|out|down|give|me|state|determine|obtain|compute"
    r"|calculate|show|help|u|derive|work|expand|first|up|to|of|for|please|can|you|i|need|taylor|maclaurin"
    r"|power|series|polynomial|expansion)\b)*+",
    re.IGNORECASE,
)


def _is_in_x(expr: str) -> bool:
    """x is the function's one letter: "e^s" and "sin(θ)" were certified as constants."""
    letters = {expr, "unread"}
    with sympy_decline():
        letters = {str(letter) for letter in parse_expression(expr, ["x"]).free_symbols}
    return letters <= {"x"}


def _count(written: str) -> int:
    return int(written) if written.isdigit() else _COUNTS.index(written.lower()) + 1


def _taylor_intent(cleaned: str, lower: str) -> MathIntent | None:
    """A Taylor or Maclaurin series: the function, its order or term count, and its centre.

    Every word after the function is one of these or the question is left to the model: "ln(x)
    around 1" was expanded about 0, "at pi" about 3, and "e^x to order 3" was o t e^x."""
    from app.modules.math.tools.expr_rewrite import math_expr_or_none

    cleaned = " ".join(cleaned.split())  # a long run of spaces was read again from each one
    # Keep a degree or order with the request, before the expression.
    cleaned = re.sub(
        r"\b(polynomial|series|expansion) of ((?:degree|order) \d{1,2}) (?=for |of )",
        r"\2 \1 ",
        cleaned,
        flags=re.I,
    )
    named = _SERIES_OF.search(cleaned)
    if named is None:
        return None
    # "the third-order Taylor polynomial of", "the first 4 terms of the Maclaurin series of".
    before = cleaned[: named.start()]
    ordinal = re.search(rf"\b{_ORDINAL}", before, re.IGNORECASE)
    first = _TERMS_BEFORE.search(before)
    stated = re.search(r"\b(?:order|degree)\s+(\d{1,2})\b", before, re.IGNORECASE)
    for read in (ordinal, first, stated):
        before = before.replace(read[0], " ") if read else before
    # "the radius of convergence of the", "the first 100 terms of the": more than was read.
    if _ASKS_FOR_IT.fullmatch(before) is None:
        return None
    order = _nth(ordinal["nth"]) if ordinal else int(stated[1]) if stated else None
    terms = _count(first[1]) if first else None
    if order is not None and terms is not None:
        return None  # "the first three terms of the third-order Taylor polynomial"
    point: str | None = None
    rest = _COURTESY.sub("", cleaned[named.end() :].rstrip(" .?"))
    if re.search(r"\^\s*\{?\d+\}?!+\Z", rest):
        return None  # "x^3!": excited, or a factorial?
    rest = re.sub(r"(?<!\d)[ .?!]++\Z|[ .?]++\Z", "", rest)  # 3! stays
    cut = _CLAUSE_STARTS.search(rest)
    expr, tail = (rest[: cut.start()], rest[cut.start() :]) if cut else (rest, "")
    while tail.strip():
        clause = _SERIES_CLAUSE.match(tail)
        if clause is None:
            return None
        if point if clause["centre"] else (order is not None or terms is not None):
            return None  # "at 0 and at 1" asks for two series
        if clause["centre"]:
            point = point_value(clause["centre"])
        elif clause["terms"]:
            terms = _count(clause["terms"])
        elif clause["nth"]:
            order = _nth(clause["nth"])
        else:
            order = int(clause["order"] or clause["power"] or clause["far"])
        tail = tail[clause.end() :]
    if not ((terms is None or 1 <= terms <= 12) and (order is None or 1 <= order <= 20)):
        return None
    point = point or "0"
    if "maclaurin" in lower and point != "0":
        return None
    if math_expr_or_none(expr.strip()) is None or not _is_in_x(expr.strip()):
        return None
    return MathIntent(
        kind="calculus",
        operation="taylor",
        expr=expr.strip(),
        taylor_n=order if order is not None else 5,
        # "to 4 terms": four non-zero terms, however high the order.
        combo_n=terms,
        limit_point=point,
        variable="x",
    )


def _partial_intent(cleaned: str, lower: str) -> MathIntent:
    """A partial derivative: the function after "of" and the variable after "wrt"."""
    var = "x"
    if "wrt" in lower:
        after = cleaned.lower().find("wrt")
        rest = cleaned[after + 3 :].strip()
        if rest:
            var = rest[0]
    elif "with respect to" in lower:
        after = lower.find("with respect to")
        rest = cleaned[after + len("with respect to") :].strip()
        if rest:
            var = rest[0]
    idx = lower.find(" of ")
    expr = cleaned[idx + 4 :] if idx != -1 else cleaned
    for stop in (" wrt", " with respect"):
        sidx = expr.lower().find(stop)
        if sidx != -1:
            expr = expr[:sidx]
    return MathIntent(
        kind="calculus",
        operation="partial",
        expr=expr.strip(),
        variable=var,
    )


def _ode_intent(cleaned: str) -> MathIntent | None:
    """A differential equation, with its initial value when one is given."""
    initial = _ODE_INITIAL_RE.search(cleaned)
    ode_source = cleaned
    initial_x: str | None = None
    initial_y: str | None = None
    if initial is not None:
        initial_x, initial_y = initial.group(2), initial.group(3)
        ode_source = cleaned[: initial.start()].rstrip(" ,;.")
        for suffix in (" with", " where", " and"):
            if ode_source.lower().endswith(suffix):
                ode_source = ode_source[: -len(suffix)].rstrip()
                break
    ode_eq = _ode_equation(ode_source)
    if ode_eq is None:
        return None
    return MathIntent(
        kind="calculus",
        operation="dsolve",
        expr=ode_eq,
        variable="x",
        initial_x=initial_x,
        initial_y=initial_y,
    )


def series_for_plot(text: str) -> MathIntent | None:
    """Read just the mathematical task in a series-and-graph request.
    The ordinary solver still requires the complete task to be understood."""
    if not asks_for_a_series(text.lower()):
        return None
    task = re.split(
        r"(?:[.;]\s+|\s+and\s+)(?=(?:show|plot|sketch|graph|draw|compare)\b)"
        r"|\s+(?:on|over)\s+(?=[-+\d\[(π])"
        r"|\s+for\s+(?=(?:\[[^]\n]+,|\([^()\n]+,|(?:[-+\d.π */]|pi)+(?:<|≤)))",
        text,
        maxsplit=1,
        flags=re.I,
    )[0]
    task = re.sub(r"^(?:plot|graph|sketch|draw)\s+", "", task.strip(), flags=re.I)
    return _taylor_intent(task, task.lower())


def _extract_taylor_or_ode(cleaned: str) -> MathIntent | None:
    lower = cleaned.lower()
    taylor_ok = asks_for_a_series(lower)
    if taylor_ok:
        series = _taylor_intent(cleaned, lower)
        of_an_equation = _SERIES_OF.search(cleaned) or "approximate" in lower
        if series is None and of_an_equation and re.search(r"dy\s*/\s*dx|\by'", lower):
            # "a Taylor polynomial for the solution of dy/dx = x^2 + y": no other reader's either.
            return declined_reading("taylor")
        return series
    if "partial" in lower and (
        "partial of " in lower
        or "partial derivative" in lower
        or " wrt" in lower
        or "with respect to" in lower
    ):
        return _partial_intent(cleaned, lower)
    if "dy/dx" in lower or "'" in cleaned or "dsolve" in lower:
        return _ode_intent(cleaned)
    return None


def _average_value_working(intent: MathIntent, answer: str) -> str | None:
    """``\\frac{1}{b - a}\\int_a^b f\\,dx``, the integral worked, then the mean."""
    from sympy import Symbol, integrate, latex, simplify

    from app.modules.math import solve as math_solve

    variable = intent.variable or "x"
    with sympy_decline() as declined:
        expr = math_solve.parse_expression(intent.expr or "", [variable])
        low = math_solve.parse_expression(str(intent.integral_lower), [])
        high = math_solve.parse_expression(str(intent.integral_upper), [])
    if declined:
        return None
    x = Symbol(variable)
    if isinstance(expr, tuple) or expr.free_symbols - {x} or high == low:
        return None
    antiderivative = integrate(expr, x)
    total = simplify(antiderivative.subs(x, high) - antiderivative.subs(x, low))
    width = simplify(high - low)
    lo, hi = latex(low), latex(high)
    integral = rf"\int_{{{lo}}}^{{{hi}}} {latex(expr)}\,d{variable}"
    return render_workout(
        Workout(
            given=(math_line(f"f({variable}) = {latex(expr)}"), math_line(rf"[{lo}, {hi}]")),
            find=(math_line(r"\bar{f}", "the average value"),),
            formula=(
                math_line(
                    rf"\bar{{f}} = \frac{{1}}{{b - a}}\int_{{a}}^{{b}} f({variable})\,d{variable}",
                    "Average value of a function",
                ),
            ),
            substitution=(
                math_line(
                    rf"{integral} = \left[{latex(antiderivative)}\right]_{{{lo}}}^{{{hi}}}"
                    rf" = {latex(total)}"
                ),
                math_line(rf"\bar{{f}} = \frac{{1}}{{{latex(width)}}} \times {latex(total)}"),
            ),
        ),
        answer,
    )


_DY_DX = re.compile(r"^\s*dy\s*/\s*dx\s*=\s*(?P<rhs>[^=]+)$", re.IGNORECASE)


def _direct_integration_working(intent: MathIntent) -> tuple[str, str] | None:
    """``dy/dx = f(x)``: integrate both sides, then the initial value fixes C.

    Returns the working and the answer, ``y = x^{2} + 1`` (or ``... + C``).
    """
    from sympy import Eq, Symbol, integrate, latex, solve, sympify

    from app.modules.math import solve as math_solve

    match = _DY_DX.match(intent.expr or "")
    if match is None:
        return None
    variable = intent.variable or "x"
    with sympy_decline() as declined:
        rate = math_solve.parse_expression(match["rhs"], [variable])
    if declined:
        return None
    x = Symbol(variable)
    if isinstance(rate, tuple) or rate.free_symbols - {x}:
        return None
    from app.modules.math.tools.school.function_value import _substituted_tex

    antiderivative = integrate(rate, x)
    integrand = rf"\left({latex(rate)}\right)" if rate.is_Add else latex(rate)
    given = [math_line(rf"\frac{{dy}}{{d{variable}}} = {latex(rate)}")]
    steps = [
        math_line(
            rf"y = \int {integrand}\,d{variable} = {latex(antiderivative)} + C",
            "integrate both sides",
        )
    ]
    answer = f"y = {latex(antiderivative)} + C"
    if intent.initial_x is not None and intent.initial_y is not None:
        x0, y0 = sympify(intent.initial_x), sympify(intent.initial_y)
        c = Symbol("C")
        constant = solve(Eq(antiderivative.subs(x, x0) + c, y0), c)
        if len(constant) != 1:
            return None
        given.append(math_line(f"y({latex(x0)}) = {latex(y0)}"))
        steps.append(
            math_line(
                rf"y({latex(x0)}) = {_substituted_tex(antiderivative, variable, x0)} + C = "
                rf"{latex(y0)} \Rightarrow C = {latex(constant[0])}",
                "use the initial value",
            )
        )
        answer = f"y = {latex(antiderivative + constant[0])}"
    working = render_workout(
        Workout(given=tuple(given), find=(math_line("y"),), steps=tuple(steps)), answer
    )
    return working, answer


def _ode_block(intent: MathIntent, expr: str, lines: list[str]) -> VerifiedMathBlock:
    """A solved differential equation, with its working when SymPy's steps or a plain
    integration give one."""
    out = solve_ode(
        expr,
        intent.variable,
        initial_x=intent.initial_x,
        initial_y=intent.initial_y,
    )
    lines.append(f"ODE: {out.latex}")
    block = finish_with_answer(lines, out.latex)
    if not out.steps:
        integrated = _direct_integration_working(intent)
        if integrated is None:
            return block
        working, answer = integrated
        return replace(finish_with_answer(lines, answer), direct_reply=working)
    labels = ["Separate variables", "Integrate both sides", "Write the general solution"]
    if len(out.steps) == 4:
        labels.append("Use the initial condition")
    steps = tuple(
        math_line(formula, note_from_label(label))
        for label, formula in zip(labels, out.steps, strict=True)
    )
    given_ode = re.sub(r"\bdy\s*/\s*dx\b", r"\\frac{dy}{dx}", intent.expr or "")
    direct = render_workout(
        Workout(given=(math_line(given_ode),), find=(math_line("y"),), steps=steps),
        out.latex,
    )
    return replace(block, direct_reply=direct)


def _identity_block(lhs: str, rhs: str, lines: list[str]) -> VerifiedMathBlock:
    """Whether ``lhs = rhs`` holds for every value, with the set and a counterexample
    when it does not."""
    holds, condition, counterexample = math_school.analyze_identity(lhs, rhs)
    if holds:
        lines.append("Identity holds for every real value in its domain.")
        return finish_with_answer(lines, "true")
    lines.append("The equality is not an identity over the real numbers.")
    details: list[str] = []
    if condition:
        lines.append(f"Equality set: {condition}")
        details.append(f"It holds only for ${condition}$.")
    if counterexample:
        lines.append(f"Counterexample: {counterexample}")
        details.append(f"For example, ${counterexample}$.")
    answer = r"\text{false}"
    direct = render_workout(
        Workout(
            given=(math_line(f"{lhs} = {rhs}"),),
            steps=(text_line("Not an identity: it is not true for every value."), *details),
        ),
        answer,
    )
    return replace(
        finish_with_answer(lines, answer),
        direct_reply=direct,
        direct_answer_binding=answer,
    )


def _average_value_block(
    intent: MathIntent, expr: str, lower: str, lines: list[str]
) -> VerifiedMathBlock | None:
    """The function's average value over ``[a, b]``, with its working."""
    from app.modules.math import formulas as math_formulas

    if intent.integral_upper is None:
        return None
    answer = math_formulas.average_value(expr, intent.variable, lower, intent.integral_upper)
    lines.append(f"Average value: {answer}")
    block = finish_with_answer(lines, answer)
    average_working = _average_value_working(intent, answer)
    return replace(block, worked_reply=average_working) if average_working else block


def _implicit_block(intent: MathIntent, lhs: str, rhs: str, lines: list[str]) -> VerifiedMathBlock:
    """``dy/dx`` by implicit differentiation, both sides differentiated in the working."""
    from app.modules.math import formulas as math_formulas
    from app.modules.math import solve as math_solve

    answer = math_formulas.implicit_derivative(lhs, rhs)
    lines.append(f"dy/dx = {answer}")
    block = finish_with_answer(lines, answer)
    with sympy_decline():
        from sympy import Derivative, Expr, Function, Symbol, diff, latex

        independent = Symbol(intent.variable or "x", real=True)
        dependent = Symbol("y", real=True)
        dependent_fn = Function("y")(independent)
        sides = [
            math_solve.parse_expression(side, [str(independent), "y"], real=True)
            for side in (lhs, rhs)
        ]
        if not all(isinstance(side, Expr) for side in sides):
            return block  # ``x == 1`` parses to False: no side to differentiate
        left, right = (side.xreplace({dependent: dependent_fn}) for side in sides)
        marker = Symbol("DERIVATIVE_MARKER")
        left_d = diff(left, independent).xreplace(
            {Derivative(dependent_fn, independent): marker, dependent_fn: dependent}
        )
        right_d = diff(right, independent).xreplace(
            {Derivative(dependent_fn, independent): marker, dependent_fn: dependent}
        )

        def _derivative_tex(value: Any) -> str:
            return (
                latex(value)
                .replace("DERIVATIVE_{MARKER}", r"\frac{dy}{dx}")
                .replace("DERIVATIVE\\_MARKER", r"\frac{dy}{dx}")
            )

        differentiated = f"{_derivative_tex(left_d)} = {_derivative_tex(right_d)}"
        given_eq = (
            f"{latex(left.xreplace({dependent_fn: dependent}))} = "
            f"{latex(right.xreplace({dependent_fn: dependent}))}"
        )
        direct = render_workout(
            Workout(
                given=(math_line(given_eq),),
                find=(math_line(r"\frac{dy}{dx}"),),
                steps=(
                    math_line(differentiated, "differentiate both sides with respect to $x$"),
                    math_line(
                        f"\\frac{{dy}}{{dx}} = {answer}",
                        "collect the $\\frac{dy}{dx}$ terms and solve",
                    ),
                ),
            ),
            f"\\frac{{dy}}{{dx}} = {answer}",
        )
        return replace(block, direct_reply=direct)
    return block


def apply_calculus_extension(
    intent: MathIntent, settings: Settings, lines: list[str]
) -> VerifiedMathBlock | None:
    if intent.operation == "taylor" and intent.expr:
        out = math_school.taylor_series(
            intent.expr,
            intent.variable,
            intent.limit_point or "0",
            intent.taylor_n or 5,
            nonzero_terms=intent.combo_n,
        )
        lines.append(f"Taylor: {out.latex}")
        return finish_with_answer(lines, out.latex)
    if (
        intent.operation == "partial"
        and intent.expr
        and intent.school_op
        not in {
            "gradient",
            "directional",
            "divergence",
            "curl",
        }
    ):
        out = math_school.partial_derivative(intent.expr, intent.variable)
        lines.append(f"Partial: {out.latex}")
        return finish_with_answer(lines, out.latex)
    if intent.operation == "dsolve" and intent.expr:
        return _ode_block(intent, intent.expr, lines)
    if intent.operation == "critical_points" and intent.expr:
        out = math_school.critical_points(intent.expr, intent.variable)
        lines.append(f"Critical points: {out.latex}")
        return finish_with_answer(lines, out.latex)
    if intent.school_op == "identity" and intent.lhs and intent.rhs:
        return _identity_block(intent.lhs, intent.rhs, lines)
    from app.modules.math import formulas as math_formulas

    if intent.school_op == "average_value" and intent.expr and intent.integral_lower is not None:
        return _average_value_block(intent, intent.expr, intent.integral_lower, lines)
    if intent.school_op == "linear_approx" and intent.expr and intent.limit_point is not None:
        answer = math_formulas.linear_approximation(
            intent.expr, intent.variable, intent.limit_point
        )
        lines.append(f"Linear approximation: {answer}")
        return finish_with_answer(lines, answer)
    if intent.school_op == "gradient" and intent.expr:
        answer = math_formulas.gradient_of(intent.expr)
        lines.append(f"Gradient: {answer}")
        return finish_with_answer(lines, answer)
    if intent.school_op == "directional" and intent.expr and intent.vec_a and intent.vec_b:
        answer = math_formulas.directional_derivative(
            intent.expr, tuple(intent.vec_a), intent.vec_b
        )
        lines.append(f"Directional derivative: {answer}")
        return finish_with_answer(lines, answer)
    if intent.school_op == "divergence" and intent.expr:
        answer = math_formulas.divergence_of(intent.expr)
        lines.append(f"Divergence: {answer}")
        return finish_with_answer(lines, answer)
    if intent.school_op == "curl" and intent.expr:
        answer = math_formulas.curl_of(intent.expr)
        lines.append(f"Curl: {answer}")
        return finish_with_answer(lines, answer)
    if intent.school_op == "implicit" and intent.lhs and intent.rhs:
        return _implicit_block(intent, intent.lhs, intent.rhs, lines)
    return None
