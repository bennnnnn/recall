"""One equation solved by SymPy as school algebra reads it: refused without its unknown or
above the degree cap, an odd root of a negative kept real, non-real roots dropped when a real
one exists, and an identity told apart from a contradiction.

Systems are ``systems.py``, inequalities ``inequalities.py``, Newton's method ``numeric.py``,
simplify/factor/expand ``expressions.py`` and calculus ``calculus.py``.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from sympy import LambertW, S, Symbol, latex, oo, simplify, solve, solveset

from app.core.config import get_settings
from app.modules.math.schemas import EquationInput, MathSolveResult, RejectedRootLatex
from app.modules.math.solve.declines import declines
from app.modules.math.solve.equation_conditions import (
    _parameter_solution_conditions,
    holds_where_undefined,
    leaves_out_endless_values,
    original_domain_conditions,
    where_defined,
)
from app.modules.math.solve.holds import bends, holds_over_a_stretch, leaves_a_value_out
from app.modules.math.solve.odd_roots import real_odd_root_solutions
from app.modules.math.solve.parse import (
    SolveServiceError,
    _expr_needs_real_domain,
    parse_equation,
)
from app.modules.math.solve.poly_size import MAX_EXPANDED_TERMS, degree_bound, expansion_size
from app.modules.math.solve.real_domain import (
    RejectedRoot,
    not_real,
    rejection,
    written_domain_rules,
)
from app.modules.math.solve.root_latex import (
    compact_root_answer_lines,
    expr_equal,
    solution_value_latex,
)


def _worked_isolation_steps(
    lhs: Any, rhs: Any, variable: str, domain_conditions: list[str], roots: tuple[Any, ...]
) -> list[str]:
    """String form of the structured equation trace for the verified-math hint."""
    from app.modules.math.solve.key_steps import (
        equation_key_steps,
        stringify_key_steps,
    )

    key_steps = equation_key_steps(lhs, rhs, variable, roots=roots)
    return stringify_key_steps(where_defined(key_steps, domain_conditions))


def _classify_no_solution(data: EquationInput, lhs: Any, rhs: Any) -> Literal["none", "infinite"]:
    """What ``solve()`` returning no root means: a contradiction ("0 = 1") or an identity
    ("2x + 4 = 2(x + 2)"). Raises when neither is proven, so nothing is claimed: ``sqrt(x^2) = x``
    holds for every x >= 0 and got "no solution", ``log(x) = log(x)`` for x > 0 alone and got
    "all real numbers" (review of #3257, 2026-12-26)."""
    difference = simplify(lhs - rhs)
    if difference.is_zero:
        rules = written_domain_rules(data.lhs, data.rhs, data.variables)
        if leaves_a_value_out(rules, data.variables[0]):
            raise SolveServiceError("True only where its roots and logarithms are defined")
        return "infinite"
    if any(str(symbol) != data.variables[0] for symbol in difference.free_symbols):
        raise SolveServiceError("True or not by the value of another letter")
    unknown = next(iter(difference.free_symbols), Symbol(data.variables[0]))
    if holds_over_a_stretch(difference, data.variables[0]) is not False:
        raise SolveServiceError("True for some values, which no root was found for")
    if bends(difference) and solveset(difference, unknown, S.Reals) is not S.EmptySet:
        # ``sqrt(x^5 - 3x + 1) = 1`` is true at 0, which ``solve()`` misses.
        raise SolveServiceError("No root was found, nor proven not to be there")
    return "none"


def _reject_high_degree(lhs: Any, rhs: Any, variables: list[str]) -> None:
    """Refuse high-degree polynomials before ``solve()`` occupies the 5s pool.

    The degree is read off the expression's tree first (``poly_size``): one within the cap
    needs no expansion. Only one the tree puts above it is expanded to read its true degree
    (terms may cancel), and only when that expansion is small: ``(x+1)^3000`` took 1.6 s to
    expand just to be refused."""
    max_degree = get_settings().math_max_poly_degree
    expr = lhs - rhs
    for name in variables:
        bound = degree_bound(expr, Symbol(name))
        if bound is not None and bound <= max_degree:
            continue
        if expansion_size(expr) > MAX_EXPANDED_TERMS:
            raise SolveServiceError("Polynomial degree too high")
        poly = expr.as_poly(Symbol(name))
        if poly is None:
            continue
        deg = poly.degree()
        # Identities like x = x have degree -oo.
        if deg == -oo:
            continue
        try:
            degree = int(deg)
        except TypeError:
            continue
        if degree > max_degree:
            raise SolveServiceError("Polynomial degree too high")


def _require_unknown(data: EquationInput, lhs: Any, rhs: Any) -> None:
    """Refuse an equation that does not contain the unknown it is solved for.

    ``F = ma`` solved for x has no x in it, and the empty solution set was
    certified as "no solution". A contradiction such as ``x - x = 5`` keeps
    its x in the written text after SymPy cancels it, so it still reads as
    one, and so does ``0 = 1``, which has no letter at all.
    """
    present = {str(symbol) for symbol in lhs.free_symbols | rhs.free_symbols}
    if not present or any(name in present for name in data.variables):
        return
    written = f"{data.lhs} {data.rhs}"
    if any(
        re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", written)
        for name in data.variables
    ):
        return
    raise SolveServiceError(f"{', '.join(data.variables)} does not appear in the equation")


def _refuse_undefined(
    data: EquationInput, difference: Any, x: Any, excluded: list[Any], found: MathSolveResult
) -> None:
    """Raise where a trig answer holds a value the written equation is not defined for."""
    left_out = [out for out in excluded if out.is_real]
    if any(simplify(difference.subs(x, out)).is_zero for out in left_out) or holds_where_undefined(
        data, difference, x
    ):
        raise SolveServiceError("Its solutions hold a value the equation leaves out")
    everything = any(r"\mathbb{R}" in values for values in found.solutions_latex)
    rules = written_domain_rules(data.lhs, data.rhs, data.variables) if everything else ()
    if leaves_a_value_out(rules, data.variables[0]):
        raise SolveServiceError("True only where its roots and logarithms are defined")


def _one_of_two(value: Any) -> bool:
    """``e^x = x + 2`` has two real roots and SymPy gives one of them, as a Lambert W: only a
    positive W has a single real value."""
    return any(not call.args[0].is_positive for call in value.atoms(LambertW))


def solve_equation(data: EquationInput) -> MathSolveResult:
    return solve_equation_with_roots(data)[0]


def solve_equation_with_roots(
    data: EquationInput,
) -> tuple[MathSolveResult, tuple[Any, ...] | None]:
    """Keep exact roots inside the solver. None denotes a periodic solution set."""
    equation, lhs, rhs = parse_equation(data)
    _require_unknown(data, lhs, rhs)
    _reject_high_degree(lhs, rhs, data.variables)
    real = _expr_needs_real_domain(data.lhs, data.rhs)
    syms = [Symbol(v, real=True) if real else Symbol(v) for v in data.variables]
    original_excluded: list[Any] = []
    domain_conditions: list[str] = []
    if len(syms) == 1:
        original_excluded, domain_conditions = original_domain_conditions(data, syms[0])
    if len(syms) == 1:
        if leaves_out_endless_values(data) and simplify(lhs - rhs).is_zero:
            raise SolveServiceError("True only where its functions are defined")
        from app.modules.math.solve.trig_equations import solve_real_trig_equation

        trig_result = solve_real_trig_equation(lhs, rhs, syms[0])
        if trig_result is not None:
            _refuse_undefined(data, lhs - rhs, syms[0], original_excluded, trig_result)
            return trig_result, None
    try:
        fractional = real_odd_root_solutions(lhs, rhs, syms[0]) if len(syms) == 1 else None
        raw_solutions = (
            [{syms[0]: value} for value in fractional]
            if fractional is not None
            else solve(equation, syms, dict=True)
        )
    except Exception as exc:
        raise SolveServiceError("Could not solve equation") from exc

    if any(_one_of_two(value) for found in raw_solutions for value in found.values()):
        raise SolveServiceError("SymPy names one of two solutions")
    if original_excluded:
        raw_solutions = [
            solution
            for solution in raw_solutions
            if all(
                sym not in solution
                or all(not expr_equal(solution[sym], value) for value in original_excluded)
                for sym in syms
            )
        ]
    rejected: list[RejectedRoot] = []
    if len(syms) == 1 and not data.complex_roots:
        raw_solutions, rejected = _in_real_domain(data, syms[0], raw_solutions)
        raw_solutions = _real_roots_when_any(raw_solutions, syms[0])

    parameter_conditions: list[str] = []
    alternate_cases: list[str] = []
    if len(syms) == 1:
        parameter_conditions, alternate_cases = _parameter_solution_conditions(
            lhs, rhs, syms[0], raw_solutions
        )

    solutions_latex: list[str] = []
    values_by_var: dict[str, list[Any]] = {}
    for sol in raw_solutions:
        for sym, val in sol.items():
            solutions_latex.append(f"{latex(sym)} = {solution_value_latex(val)}")
            values_by_var.setdefault(str(sym), []).append(val)

    if not solutions_latex and raw_solutions:
        solutions_latex = [latex(s) for s in raw_solutions]

    roots = tuple(values_by_var.get(data.variables[0], ())) if len(syms) == 1 else ()
    canonical_solutions_latex: list[str] = []
    if len(data.variables) == 1 and data.variables[0] in values_by_var:
        canonical_solutions_latex = compact_root_answer_lines(
            data.variables[0],
            values_by_var[data.variables[0]],
        )

    steps = [
        f"Equation: {latex(lhs)} = {latex(rhs)}",
    ]
    # Include verified intermediate isolation steps for the common single-
    # variable forms so the model copies them instead of inventing wrong ones.
    if len(data.variables) == 1:
        steps.extend(_worked_isolation_steps(lhs, rhs, data.variables[0], domain_conditions, roots))

    solution_kind = _concluded(steps, solutions_latex, rejected, lhs, rhs, data, domain_conditions)
    result = MathSolveResult(
        solutions_latex=solutions_latex,
        canonical_solutions_latex=canonical_solutions_latex,
        root_aggregates_latex=_root_aggregates(
            data, lhs, rhs, values_by_var.get(data.variables[0], [])
        ),
        steps=steps,
        lhs_latex=latex(lhs),
        rhs_latex=latex(rhs),
        solution_kind=solution_kind,
        domain_conditions_latex=[*domain_conditions, *parameter_conditions],
        alternate_cases_latex=alternate_cases,
        rejected_roots=[RejectedRootLatex(root=item.root, why=item.why) for item in rejected],
    )
    return result, roots


def _root_aggregates(data: EquationInput, lhs: Any, rhs: Any, values: list[Any]) -> list[str]:
    """Aggregate exactly the same finite, distinct roots displayed in this solution."""
    from sympy import prod

    if not data.root_aggregates or len(data.variables) != 1 or len(values) < 2:
        return []
    if data.both_roots and len(values) != 2:
        return []
    if any(value.free_symbols or value.is_finite is not True for value in values):
        return []
    # A list of solutions has no multiplicities. Only certify the aggregate when
    # these distinct values account for every polynomial root.
    variable = next(
        (s for s in lhs.free_symbols | rhs.free_symbols if str(s) == data.variables[0]), None
    )
    if variable is None:
        return []
    polynomial = (lhs - rhs).as_poly(variable)
    if polynomial is None or polynomial.degree() != len(values):
        return []
    lines = []
    for operation in data.root_aggregates:
        value = simplify(sum(values) if operation == "sum" else prod(values))
        lines.append(rf"\text{{{operation.title()} of roots}} = {solution_value_latex(value)}")
    return lines


def _concluded(
    steps: list[str],
    solutions_latex: list[str],
    rejected: list[RejectedRoot],
    lhs: Any,
    rhs: Any,
    data: EquationInput,
    domain_conditions: list[str],
) -> Literal["finite", "none", "infinite"]:
    """The roots rejected (each one the trace did not check itself), then what the solve
    concludes, written into ``steps``."""
    steps.extend(
        f"Check {item.root} in the original equation: {item.why}, so it is rejected."
        for item in rejected
        if not any(step.startswith(f"Check ${item.root}$") for step in steps)
    )
    found = bool(solutions_latex or rejected)
    if found and bends(lhs - rhs) and holds_over_a_stretch(lhs - rhs, data.variables[0]):
        raise SolveServiceError("True over a stretch of values, not at these alone")
    if solutions_latex:
        steps.append(f"Solutions: {', '.join(solutions_latex)}")
        return "finite"
    if rejected:
        steps.append("No real solution: every root SymPy found is rejected above.")
        return "none"
    kind = _classify_no_solution(data, lhs, rhs)
    if kind == "infinite":
        where = "wherever both sides are defined" if domain_conditions else "for all values"
        steps.append(f"Infinitely many solutions (equation is an identity, true {where}).")
    else:
        steps.append(
            "No solution: no value both sides are defined for makes them equal."
            if domain_conditions
            else "No solutions found (equation is a contradiction)."
        )
    return kind


def _in_real_domain(
    data: EquationInput, sym: Any, solutions: list[dict[Any, Any]]
) -> tuple[list[dict[Any, Any]], list[RejectedRoot]]:
    """The roots the equation as written allows over the reals, and each one it rejects.

    A logarithm needs a positive argument and an even root a radicand >= 0 (``real_domain``).
    A question that asked for real solutions keeps no non-real root: when no real one is
    left, each is rejected as not real (``x^2 + 1 = 0`` over the reals has none); beside a
    real one they go unsaid, as ``_real_roots_when_any`` drops them.
    """
    rules = written_domain_rules(data.lhs, data.rhs, data.variables)
    kept: list[dict[Any, Any]] = []
    rejected: list[RejectedRoot] = []
    for solution in solutions:
        value = solution.get(sym)
        why = None if value is None else rejection(rules, str(sym), value)
        if why is None:
            kept.append(solution)
        else:
            rejected.append(RejectedRoot(root=f"{latex(sym)} = {latex(value)}", why=why))
    if not data.real_only:
        return kept, rejected
    unreal = [item for item in kept if known_realness(item.get(sym)) is False]
    if len(unreal) < len(kept):
        return [item for item in kept if item not in unreal], rejected
    return [], [*rejected, *(not_real(str(sym), item[sym]) for item in unreal)]


def _real_roots_when_any(solutions: list[dict[Any, Any]], sym: Any) -> list[dict[Any, Any]]:
    """Drop non-real roots when a real one exists: ``x^3 = 8`` is ``x = 2``.

    A root whose realness SymPy cannot decide (it depends on a parameter) is
    kept. With no real root, every root stays, so ``x^2 + 1 = 0`` keeps ``±i``.
    """
    real = [solution for solution in solutions if known_realness(solution.get(sym)) is True]
    if not real:
        return solutions
    return [solution for solution in solutions if known_realness(solution.get(sym)) is not False]


@declines(None)
def known_realness(value: Any) -> bool | None:
    if value is None:
        return None
    return value.is_real
