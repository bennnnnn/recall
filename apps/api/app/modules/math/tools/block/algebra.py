"""Equation / inequality / system / Newton verified blocks."""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from app.core.config import Settings
from app.modules.math import solve as math_solve
from app.modules.math.root_aggregate_request import root_aggregate_request
from app.modules.math.schemas import (
    EquationInput,
    MathIntent,
    MathSolveResult,
    NewtonMethodInput,
    SystemOfEquationsInput,
)
from app.modules.math.solve.declines import declines, sympy_decline
from app.modules.math.solve.equation_conditions import (
    original_domain_conditions,
    where_defined,
    zero_power_bases,
)
from app.modules.math.solve.extract_eq import free_standing_equation
from app.modules.math.solve.key_steps import (
    KeyStep,
    equation_check_latex,
    equation_key_steps,
    rewrite_label,
    stringify_key_steps,
    used_factor_trace,
    written_side,
)
from app.modules.math.solve.odd_roots import real_odd_root_solutions
from app.modules.math.solve.parse import parse_equation as parse_eq
from app.modules.math.solve.real_domain import with_rejected_roots
from app.modules.math.solve.step_rules import (
    evaluate_powers,
    substitution_check,
    with_powers_evaluated,
)
from app.modules.math.solve.system_traces import system_trace
from app.modules.math.solve.traces import compound_inequality_trace, inequality_trace
from app.modules.math.tools.answer_text import (
    _format_equation_answer,
    _format_system_answer,
)
from app.modules.math.tools.canonical import _diagram_block, finish_with_answer
from app.services.solving import VerifiedMathBlock


def _number_line_interval_latex(spec: object) -> str | None:
    intervals = getattr(spec, "intervals", None)
    if not intervals:
        return None

    def endpoint(value: float | None, *, left: bool) -> str:
        if value is None:
            return r"-\infty" if left else r"\infty"
        return str(int(value)) if float(value).is_integer() else f"{value:g}"

    pieces: list[str] = []
    for interval in intervals:
        left_bracket = "[" if interval.start_inclusive else "("
        right_bracket = "]" if interval.end_inclusive else ")"
        pieces.append(
            rf"\left{left_bracket}{endpoint(interval.start, left=True)},\;"
            rf"{endpoint(interval.end, left=False)}\right{right_bracket}"
        )
    return r" \cup ".join(pieces)


@declines(False)
def _rational_interval_is_clearer(intent: MathIntent) -> bool:
    """Use intervals for sign-chart problems with both zeros and poles."""
    from sympy import Expr

    lhs = math_solve.parse_expression(intent.lhs or "", [intent.variable], real=True)
    rhs = math_solve.parse_expression(intent.rhs or "", [intent.variable], real=True)
    if not (isinstance(lhs, Expr) and isinstance(rhs, Expr)):
        return False
    parsed = lhs - rhs
    variable = next(
        (symbol for symbol in parsed.free_symbols if str(symbol) == intent.variable),
        None,
    )
    if variable is None:
        return False
    numerator, denominator = parsed.as_numer_denom()
    return variable in denominator.free_symbols and variable in numerator.free_symbols


_EXPLICIT_COMPLEX_ROOT_CUE = re.compile(
    r"\b(?:complex|imaginary)\b|\\mathbb\{C\}|\u2102",
    re.IGNORECASE,
)
# "do not include complex solutions", "only real ones, not complex"; "if no real solution exists,
# give the complex ones" and "not only real but complex" ask for them.
_COMPLEX_LEFT_OUT = re.compile(
    r"(?:\b(?:no|not|non|never|without|except|exclud\w*|ignor\w*|omit\w*|skip\w*|avoid\w*"
    r"|discard\w*|reject\w*)|n['\u2019]t)(?:[\s-]+(?!real\b)\w+){0,4}[\s-]+(?:complex|imaginary)\b"
    r"|(?<!not )\bonly\s+(?:the\s+)?real\b|\breal\s+(?:\w+\s+)?only\b",
    re.IGNORECASE,
)
# "Do not ignore complex roots" asks for them.
_KEPT_IN = re.compile(
    r"(?:\b(?:not|never)|n['\u2019]t)\s+(?:exclud|ignor|omit|skip|avoid|discard|reject|forget"
    r"|neglect|leav|miss)\w*",
    re.IGNORECASE,
)
_ALL_ROOTS_CUE = re.compile(r"\ball\s+(?:the\s+)?(?:roots|solutions|zeros|zeroes)\b", re.I)


def _leaves_complex_out(text: str) -> bool:
    return _COMPLEX_LEFT_OUT.search(_KEPT_IN.sub("", text)) is not None


def names_complex_numbers(text: str) -> bool:
    """ "complex solutions", "in \\mathbb{C}": the answers need not be real."""
    return bool(_EXPLICIT_COMPLEX_ROOT_CUE.search(text) and not _leaves_complex_out(text))


def wants_complex_roots(text: str) -> bool:
    """An explicit domain takes priority over a request for all roots."""
    return bool(
        names_complex_numbers(text)
        or (
            _ALL_ROOTS_CUE.search(text)
            and not _REAL_DOMAIN_CUE.search(text)
            and not _leaves_complex_out(text)
        )
    )


# A real domain stated: "over the reals", "in \\mathbb{R}" (or its symbol), "for real x",
# "real roots", "where x is a real number". "non-real" and "unreal" are not.
_REAL_SET = r"(?:\u211D|\\mathbb\s*\{\s*R\s*\})"
_REAL_DOMAIN_CUE = re.compile(
    r"\b(?:over|in|on)\s+(?:the\s+)?(?:set\s+of\s+)?(?:reals|real\s+(?:numbers|line))\b"
    rf"|\b(?:over|in|on)\s+{_REAL_SET}"
    rf"|\b[a-z]\s*(?:\u2208|\\in\b)\s*{_REAL_SET}"
    r"|\b(?:for\s+(?:all\s+|every\s+|any\s+)?|all\s+|every\s+|any\s+)"
    r"real\s+(?:numbers?\s+|values?\s+(?:of\s+)?)?[a-z]\b"
    # "not only (the) real roots" asks for every root.
    r"|(?<![\w-])(?<!not only )(?<!not just )(?<!not only the )(?<!not just the )"
    r"real(?:[-\s]+number)?\s+(?:roots?|solutions?|zeros?|zeroes?|values?)\b"
    r"|\b[a-z]\s+(?:is|be|must\s+be)\s+(?:an?\s+)?real(?:\s+numbers?)?\b",
    re.IGNORECASE,
)


def wants_real_roots(text: str) -> bool:
    """``x^2 + 1 = 0 over the reals`` has no solution; ``solve x^2 + 1 = 0`` is ±i.

    A question that also asks for complex roots keeps them; one that names them to leave
    them out has only the real ones.
    """
    if _leaves_complex_out(text):
        return True
    return _REAL_DOMAIN_CUE.search(text) is not None and not names_complex_numbers(text)


def _written_given(
    intent: MathIntent,
    lhs: Any,
    rhs: Any,
    key_steps: list[KeyStep],
    result: Any,
) -> tuple[str, list[KeyStep]]:
    """Given is the equation as typed; the solver's tidy form is the first step.

    ``3(x-2)+4 = 2x+5`` used to show ``Given: 3x - 2 = 2x + 5`` with the
    expansion silently done. The typed form comes first and the expansion (or
    the collected like terms) is its own line, the same equation the trace
    then starts from.
    """
    evaluated = f"{result.lhs_latex} = {result.rhs_latex}"
    variables = [intent.variable or "x"]
    left = written_side(intent.lhs or "", variables)
    right = written_side(intent.rhs or "", variables)
    if left is None or right is None:
        return evaluated, key_steps
    written = f"{left[1]} = {right[1]}"
    if written == evaluated or not key_steps:
        return written if key_steps else evaluated, key_steps
    if r"\log" in written:
        return written, key_steps
    label = rewrite_label(left[0], lhs) or rewrite_label(right[0], rhs)
    # ``5^2`` typed is ``25`` to the solver; that number work is its own step,
    # then the equation it gives (a Simplify line joins that step).
    powers = evaluate_powers(left[0], right[0])
    if powers is not None:
        left_tex = with_powers_evaluated(left[1], left[0])
        replaced = f"{left_tex} = {with_powers_evaluated(right[1], right[0])}"
        steps = [KeyStep(label=powers[0], formula=powers[1])]
        steps.append(KeyStep(label="Simplify", formula=replaced))
        if replaced != evaluated:
            # ``x^2 + 8 \cdot 3`` still has number work before ``x^2 + 24``.
            product = re.search(r"\d\s*\\cdot\s*\d", replaced) is not None
            arithmetic = "Multiply the numbers" if product else "Calculate"
            steps.append(KeyStep(label=label or arithmetic, formula=evaluated))
        return written, [*steps, *key_steps]
    if label is None:
        return written, key_steps
    return written, [KeyStep(label=label, formula=evaluated), *key_steps]


def _typed_check(intent: MathIntent, lhs: Any, rhs: Any) -> str | None:
    """The check substitutes into the equation as typed, else the solver's sides."""
    variable = intent.variable or "x"
    left = written_side(intent.lhs or "", [variable])
    right = written_side(intent.rhs or "", [variable])
    if left is not None and right is not None:
        typed = substitution_check(left[1], right[1], lhs, rhs, variable)
        if typed is not None:
            return typed
    return equation_check_latex(lhs, rhs, variable)


def equation_answer(result: Any, variable: str) -> str:
    """The card: the roots, or "no real solution" when every root was rejected, with the
    conditions and parameter cases that qualify them."""
    from sympy import Symbol, latex

    variable = latex(Symbol(variable))  # theta is drawn as its letter
    answer = _format_equation_answer(
        result.canonical_solutions_latex or result.solutions_latex,
        result.solution_kind,
    )
    if result.rejected_roots and not result.solutions_latex:
        answer = r"\text{no real solution}"
    if result.domain_conditions_latex:
        conditions_to_display = result.domain_conditions_latex
        if result.solution_kind == "finite":
            variable_exclusion = rf"{variable} \ne "
            # Finite roots already satisfy any original x-domain exclusions;
            # keep those restrictions in the working, not in the result chip.
            # Parameter conditions (for example a != 0 in ax=5) still belong
            # in the final because they change whether the formula is valid.
            conditions_to_display = [
                condition
                for condition in conditions_to_display
                if not condition.startswith(variable_exclusion)
            ]
        conditions = r",\; ".join(conditions_to_display)
        if result.solution_kind == "infinite":
            answer = rf"{variable} \in \mathbb{{R}},\; {conditions}"
        elif conditions:
            answer = rf"{answer},\quad {conditions}"
    if result.alternate_cases_latex:
        answer = answer + "\n" + r";\quad ".join(result.alternate_cases_latex)
    return answer


def _zero_exponent_step(intent: MathIntent) -> KeyStep | None:
    """The law an equation holding ``x^0`` needs before it is worked."""
    from sympy import latex

    bases = zero_power_bases(intent.lhs or "", intent.rhs or "", intent.variable or "x")
    if not bases:
        return None
    base = latex(bases[0])
    written = base if bases[0].is_Symbol else rf"\left({base}\right)"
    return KeyStep(
        label="Use the zero-exponent law",
        formula=rf"{written}^0 = 1",
        reason="any nonzero base raised to the zero power equals 1",
        conditions=rf"{base} \ne 0",
    )


def _roots_left_out(eq: EquationInput, lhs: Any, rhs: Any) -> list[str]:
    """``x \\ne 0`` for each root of the simplified sides the written equation leaves out."""
    from sympy import Symbol, latex, simplify

    symbol = Symbol(eq.variables[0])
    unknown = next((s for s in (lhs - rhs).free_symbols if str(s) == str(symbol)), symbol)
    return [
        rf"{latex(symbol)} \ne {latex(value)}"
        for value in original_domain_conditions(eq, symbol)[0]
        if simplify((lhs - rhs).subs(unknown, value)).is_zero
    ]


def _left_out_step(result: MathSolveResult, left_out: list[str]) -> list[KeyStep]:
    """``x^0 + x^2 = 1`` is worked to ``x = 0``, which its zero power leaves out. ``x^0 = 1``
    holds for every other x, so its working rejects nothing."""
    if not left_out or result.solution_kind == "infinite":
        return []
    kept = " \\text{ or } ".join(result.solutions_latex) or r"\text{no solution}"
    conditions = r",\; ".join(left_out)
    return [KeyStep(label="Reject excluded values", formula=kept, conditions=conditions)]


def _decimals(
    intent: MathIntent, eq: EquationInput, lhs: Any, rhs: Any, result: MathSolveResult
) -> list[str]:
    """Each root of the answer to six figures, or none where they can't be worked out."""
    approximations: list[str] = []
    with sympy_decline():
        from sympy import Eq, Symbol, latex, simplify, solve

        variable = next(
            (
                symbol
                for symbol in getattr(lhs, "free_symbols", set())
                | getattr(rhs, "free_symbols", set())
                if str(symbol) == (intent.variable or "x")
            ),
            Symbol(intent.variable or "x"),
        )
        # An odd root of a negative is real here, as the solver has it: ``x^(2/3) = 2`` has two.
        values = real_odd_root_solutions(lhs, rhs, variable) or solve(Eq(lhs, rhs), variable)
        if not eq.complex_roots and any(value.is_real for value in values):
            # The answer to ``x^4 = 16`` is 2 and -2: 2i and -2i are not in it.
            values = [value for value in values if value.is_real is not False]
        # One rejected, or that the written equation leaves out, is no approximation.
        rejected = {root.root for root in result.rejected_roots}
        excluded = original_domain_conditions(eq, variable)[0]
        approximations = [
            str(latex(value.evalf(6)))
            for value in values
            if f"{latex(variable)} = {latex(value)}" not in rejected
            and not any(simplify(value - out).is_zero for out in excluded)
        ]
    return approximations


def _verified_block_equation(
    intent: MathIntent, settings: Settings, lines: list[str]
) -> VerifiedMathBlock | None:
    if not (intent.lhs and intent.rhs):
        return None
    request = intent._request_text or ""
    aggregates = intent._root_aggregate_request or root_aggregate_request(request)
    eq = EquationInput(
        lhs=intent.lhs,
        rhs=intent.rhs,
        variables=[intent.variable],
        complex_roots=wants_complex_roots(request),
        real_only=wants_real_roots(request),
        root_aggregates=aggregates.operations if aggregates else (),
        both_roots=bool(aggregates and aggregates.both),
    )
    result = math_solve.solve_equation(eq)
    lines.extend(result.steps)
    answer = equation_answer(result, intent.variable)
    if aggregates is not None:
        if not result.root_aggregates_latex:
            return None
        row_break = r" \\" + "\n"
        rows = row_break.join([answer, *result.root_aggregates_latex])
        answer = f"\\begin{{gathered}}\n{rows}\n\\end{{gathered}}"
        lines.extend(result.root_aggregates_latex)
    _, lhs, rhs = parse_eq(eq)
    key_steps = equation_key_steps(
        lhs,
        rhs,
        intent.variable or "x",
        force_quadratic_formula=intent.school_op == "quadratic_formula",
    )
    zero_step = _zero_exponent_step(intent)
    left_out = _roots_left_out(eq, lhs, rhs)
    if zero_step is not None:
        key_steps = [zero_step, *key_steps]
        lines.insert(0, f"Zero-exponent law: {zero_step.formula} for {zero_step.conditions}.")
    if key_steps and not any(step.label.startswith("Reject") for step in key_steps):
        key_steps = [*key_steps, *_left_out_step(result, left_out)]
    key_steps = with_rejected_roots(
        where_defined(key_steps, result.domain_conditions_latex), result
    )
    given_latex, key_steps = _written_given(intent, lhs, rhs, key_steps, result)
    # The check puts in every root of the simplified sides, one the equation leaves out too.
    checkable = not result.rejected_roots and not left_out
    alt = None
    if used_factor_trace(key_steps):
        alt = "You can also use the quadratic formula and check the roots in the original equation."
    block = finish_with_answer(
        lines,
        answer,
        key_steps=key_steps,
        given_latex=given_latex,
        check_latex=_typed_check(intent, lhs, rhs) if checkable else None,
        alternate_method_note=alt,
    )
    # Count accepted roots before presentation combines them. An extra request
    # beside the equation must still reach the model, even with several roots.
    root_count = len(result.solutions_latex)
    equation = free_standing_equation(request) if root_count > 1 else None
    block = replace(
        block,
        standalone_root_count=root_count if equation and not equation[0] and not equation[2] else 0,
        domain_conditions=tuple(result.domain_conditions_latex),
        excluded_values=tuple(
            condition for condition in result.domain_conditions_latex if r"\ne" in condition
        ),
    )
    if intent.school_op != "exact_and_decimal":
        return block
    approximations = _decimals(intent, eq, lhs, rhs, result)
    if not approximations:
        return block
    approx_answer = r" \text{ or } ".join(
        f"{intent.variable or 'x'} \\approx {value}" for value in approximations
    )
    direct = (
        f"**Exact answer**\n\n${answer}$\n\n"
        f"**Decimal approximation**\n\n${approx_answer}$\n\n"
        f"```answer\n{answer}\n```\n"
    )
    return replace(block, direct_reply=direct)


def _verified_block_inequality(
    intent: MathIntent, settings: Settings, lines: list[str]
) -> VerifiedMathBlock | None:
    if not (intent.lhs and intent.rhs and intent.comparator):
        return None
    if intent.lower is not None and intent.comparator_upper is not None:
        result = math_solve.solve_compound_inequality(
            intent.lower,
            intent.comparator,
            intent.lhs,
            intent.comparator_upper,
            intent.rhs,
            intent.variable,
        )
    else:
        result = math_solve.solve_inequality(
            intent.lhs,
            intent.rhs,
            intent.variable,
            intent.comparator,
        )
    lines.extend(result.steps)
    answer = _format_equation_answer(result.solutions_latex, result.solution_kind)
    if intent.lower is not None and intent.comparator_upper is not None:
        key_steps, given = compound_inequality_trace(
            intent.lower,
            intent.comparator,
            intent.lhs,
            intent.comparator_upper,
            intent.rhs,
            intent.variable,
        )
    else:
        key_steps, given = inequality_trace(
            intent.lhs, intent.rhs, intent.variable, intent.comparator
        )
    lines.extend(stringify_key_steps(key_steps))
    # Reconstruct the inequality text ("x > 4" / "1 < x < 5") so the
    # number-line builder can render the solution set as a diagram. The
    # model often emits a malformed ```graph fence for the number line and
    # validate_math_fences then shows "Could not render that diagram.";
    # attaching the verified number_line as canonical_fence lets the
    # post-stream rewriter replace that broken fence with the real one.
    if intent.lower is not None and intent.comparator_upper is not None:
        ineq_text = (
            f"{intent.lower} {intent.comparator} {intent.lhs} "
            f"{intent.comparator_upper} {intent.rhs}"
        )
    else:
        ineq_text = f"{intent.lhs} {intent.comparator} {intent.rhs}"
    line_spec = math_solve.number_line_spec_from_expr(ineq_text, intent.variable)
    if line_spec is not None:
        # SymPy prints ``x \leq -2 \wedge -\infty < x``; the trace's last
        # line (``x \le -2``) is the same verified set, spelled for people.
        return replace(
            _diagram_block(
                lines,
                line_spec,
                answer,
                display_answer=(
                    key_steps[-1].formula
                    if key_steps
                    else (
                        _number_line_interval_latex(line_spec)
                        if _rational_interval_is_clearer(intent)
                        else None
                    )
                ),
            ),
            key_steps=tuple(key_steps),
            given_latex=given,
        )
    return finish_with_answer(lines, answer, key_steps=key_steps, given_latex=given)


def _verified_block_system(
    intent: MathIntent, settings: Settings, lines: list[str]
) -> VerifiedMathBlock | None:
    if not intent.system_equations:
        return None
    capped_equations = [
        (
            lhs,
            rhs,
        )
        for lhs, rhs in intent.system_equations
    ]
    sys_input = SystemOfEquationsInput(
        equations=capped_equations,
        variables=intent.system_variables or ["x", "y"],
        complex_solutions=names_complex_numbers(intent._request_text or ""),
    )
    sys_result = math_solve.solve_system(sys_input)
    lines.extend(sys_result.steps)
    answer = _format_system_answer(sys_result.solutions, sys_result.solution_kind)
    key_steps, given, check = system_trace(capped_equations, sys_input.variables)
    lines.extend(stringify_key_steps(key_steps))
    return finish_with_answer(
        lines, answer, key_steps=key_steps, given_latex=given, check_latex=check
    )


@declines(None)
def _exact_root(newton_input: NewtonMethodInput, root: float) -> Any | None:
    """The root itself, when Newton's value is one exactly or stops just short of a simple
    one: f(2) is 0 for x^2 - 5x + 6, so its card is x = 2, and x^3 + x stopped at
    3.3e-07, short of 0 (review of #2817). Only a value the equation holds at exactly is
    returned; None keeps the approximation."""
    from sympy import Rational, Symbol, nsimplify

    from app.modules.math.solve.parse import parse_expression

    expr = parse_expression(newton_input.expr, [newton_input.variable])
    symbol = Symbol(newton_input.variable)
    for candidate in (Rational(f"{root:g}"), nsimplify(root, tolerance=1e-6, rational=True)):
        if expr.subs(symbol, candidate) == 0:
            return candidate
    return None


def _verified_block_numerical_method(
    intent: MathIntent, settings: Settings, lines: list[str]
) -> VerifiedMathBlock | None:
    if intent.numeric_rule is not None:
        # A named rule, or Newton for a named number of steps: worked as asked.
        from app.modules.math.tools.block.approximation import approximation_block

        return approximation_block(intent, settings)
    if not (intent.expr and intent.newton_guess is not None):
        return None
    newton_input = NewtonMethodInput(
        expr=intent.expr,
        variable=intent.variable,
        initial_guess=intent.newton_guess,
    )
    newton_result = math_solve.newton_method(newton_input)
    lines.append(f"Newton's method for {newton_input.expr} = 0, x0 = {newton_input.initial_guess}:")
    for step in newton_result.iterations:
        lines.append(f"  n={step.n}: x_{step.n} = {step.x_n}, f(x_{step.n}) = {step.f_x_n}")
    if not newton_result.converged or newton_result.root is None:
        lines.append(
            f"Did not converge within {newton_result.iterations_used} iterations "
            "(the derivative may have vanished, or more iterations are needed)."
        )
        # No ```answer — post-stream must not force a root that was not found.
        return VerifiedMathBlock(
            text="\n".join(lines),
            newton_input=newton_input.model_copy(deep=True),
            newton_result=newton_result.model_copy(deep=True),
        )

    lines.append(
        f"Converged after {newton_result.iterations_used} iterations: root ≈ {newton_result.root}"
    )
    from sympy import latex

    exact = _exact_root(newton_input, newton_result.root)
    answer = str(exact) if exact is not None else f"{newton_result.root:g}"
    shown = latex(exact) if exact is not None else answer
    relation = "=" if exact is not None else r"\approx"
    return replace(
        finish_with_answer(lines, answer),
        # A numerical root is an approximation of the variable; its card says so, unless
        # the value is the root itself (x ≈ 2 on an exact 2, live 2026-12-03).
        display_answer=rf"{newton_input.variable} {relation} {shown}",
        newton_input=newton_input.model_copy(deep=True),
        newton_result=newton_result.model_copy(deep=True),
    )
