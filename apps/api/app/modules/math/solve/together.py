"""Equations solved together over the reals: the one solver behind a system sent in chat and one
typed on the calculator page."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Literal

from sympy import (
    Abs,
    Eq,
    Function,
    Poly,
    Pow,
    S,
    Symbol,
    exp,
    expand_complex,
    im,
    linear_eq_to_matrix,
    log,
    nsimplify,
    simplify,
    solve,
    solveset,
)
from sympy.solvers.solveset import NonlinearError

from app.modules.math.solve.equations import known_realness
from app.modules.math.solve.holds import bends, holds_over_a_stretch
from app.services.solving import SolveServiceError

SystemKind = Literal["finite", "none", "none_real", "infinite"]
# The functions every solution is found and checked for (``_insides`` has the logarithm's).
_CHECKED = (Abs, exp, log)
# Past it a value is roots of roots: too long to show, and many seconds to check.
_MAX_OPERATIONS = 40


@dataclass(frozen=True)
class Together:
    kind: SystemKind
    solutions: list[dict[Any, Any]] = field(default_factory=list)


def solved_together(
    pairs: list[tuple[Any, Any]],
    unknowns: list[Any],
    *,
    written: tuple[Any, ...] = (),
    complex_solutions: bool = False,
) -> Together:
    """The ``unknowns`` (plain symbols) that make both sides of every pair equal. ``written`` is
    each side with nothing cancelled, whose roots and logarithms must be real at a solution.
    Raises where that is not proven."""
    # Decimals as the fractions they are: ``0.1x + 0.2y = 0.3`` gives 5/3, not 1.66666666666667.
    pairs = [(nsimplify(lhs, rational=True), nsimplify(rhs, rational=True)) for lhs, rhs in pairs]
    sides = [side for pair in pairs for side in pair]
    calls = {call for side in (*sides, *written) for call in side.atoms(Function)}
    if any(call.free_symbols and not isinstance(call, _CHECKED) for call in calls):
        # ``sin(x) = 0`` with ``y = x`` is true at every n pi; ``solve()`` gives 0 and pi. And
        # ``asin(x)`` on both sides of a row cancels, and is not real at x = 2.
        raise SolveServiceError("A function whose solutions are not all known, or not checked")
    try:
        found = solve([Eq(lhs, rhs) for lhs, rhs in pairs], unknowns, dict=True)
    except Exception as exc:
        raise SolveServiceError("Could not solve system of equations") from exc
    if not found:
        _refuse_unproven(pairs, {str(unknown) for unknown in unknowns})
        same = all(simplify(lhs - rhs).is_zero for lhs, rhs in pairs)
        if same and not complex_solutions:
            _refuse_a_part(written, {})
        return Together("infinite" if same else "none")
    if any(side.free_symbols - set(unknowns) for side in sides):
        _refuse_special_values(pairs, unknowns)
    if any(value.count_ops() > _MAX_OPERATIONS for sol in found for value in sol.values()):
        raise SolveServiceError("A solution too long to show")
    # School algebra is over the reals: a curve and a line that never meet have no real
    # solution, not two complex ones, unless the request asks for those.
    kept = [
        sol
        for sol in found
        if complex_solutions
        or (all(map(_may_be_real, sol.values())) and _defined_over_the_reals(written, sol))
    ]
    if not kept:
        return Together("none_real")
    # An unknown left out of a solution (``x = 0`` with ``xy = 0``) can be anything.
    if any(
        len(sol) < len(unknowns) or any(v.free_symbols & set(unknowns) for v in sol.values())
        for sol in kept
    ):
        if not complex_solutions and not all(map(_is_real_family, _values(kept))):
            raise SolveServiceError("Solutions that may not be real")
        for sol in () if complex_solutions else kept:
            _refuse_a_part(written, sol)
        return Together("infinite", kept)
    if any(simplify((lhs - rhs).subs(sol)) != 0 for lhs, rhs in pairs for sol in kept):
        raise SolveServiceError("A solution that does not fit the equations")
    return Together("finite", kept)


def _refuse_special_values(pairs: list[tuple[Any, Any]], unknowns: list[Any]) -> None:
    """Raise unless one solution holds whatever the other letters are: ``a x = 0`` gives x = 0,
    and any x where a = 0. ``x + y = a`` with ``x - y = b`` has the one, always."""
    try:
        coefficients, _ = linear_eq_to_matrix([lhs - rhs for lhs, rhs in pairs], unknowns)
    except NonlinearError as exc:
        raise SolveServiceError("Its solutions depend on another letter") from exc
    if coefficients.free_symbols or coefficients.rank() < len(unknowns):
        raise SolveServiceError("Its solutions depend on another letter")


def _values(solutions: list[dict[Any, Any]]) -> list[Any]:
    return [value for solution in solutions for value in solution.values()]


def _may_be_real(value: Any) -> bool:
    """False for a number that is not real. SymPy leaves ``5/2 - sqrt(23) i / 2`` undecided until
    its imaginary part is taken out."""
    if value.free_symbols:
        return known_realness(value) is not False
    if (known := known_realness(value)) is not None:
        return known
    imaginary = simplify(im(expand_complex(value)))
    if imaginary.is_zero is None:
        raise SolveServiceError("Not known to be real")
    return bool(imaginary.is_zero)


def _insides(written: tuple[Any, ...]) -> Iterator[tuple[Any, bool]]:
    """What stands under each even root (true) and in each logarithm (false)."""
    for side in written:
        for root in side.atoms(Pow):
            exponent = nsimplify(simplify(root.exp), rational=True)  # 0.5 is 1/2
            if exponent.is_Rational and exponent.q % 2 == 0:
                yield root.base, True
        for call in side.atoms(log):
            yield call.args[0], False


def _defined_over_the_reals(written: tuple[Any, ...], solution: dict[Any, Any]) -> bool:
    """No even root of a negative and no logarithm of nothing or less: ``sqrt(x-3) = sqrt(1-x)``
    is i = i at 2."""
    for inside, under_root in _insides(written):
        value = simplify(inside.subs(solution))
        if value.is_negative if under_root else value.is_positive is False:
            return False
    return True


def _refuse_a_part(written: tuple[Any, ...], solution: dict[Any, Any]) -> None:
    """Raise where a letter left free is under a root or in a logarithm: ``sqrt(x) + y =
    sqrt(x) + 2`` with ``2y = 4`` is true for x >= 0 alone, not for any x."""
    if any(inside.subs(solution).free_symbols for inside, _ in _insides(written)):
        raise SolveServiceError("True only where its roots and logarithms are defined")


def _is_real_family(value: Any) -> bool:
    """Real at every value of the letters left free. ``x^2+y^2=0`` written twice is
    ``x = ±iy``, real only at 0, and was given infinitely many solutions."""
    letters = sorted(value.free_symbols, key=str)
    if not letters:
        return _may_be_real(value)
    return bool(value.is_polynomial(*letters)) and all(
        known_realness(number) is True for number in Poly(value, *letters).coeffs()
    )


def _refuse_unproven(pairs: list[tuple[Any, Any]], variables: set[str]) -> None:
    """Raise where ``solve()`` found nothing though one of the equations holds over a stretch:
    ``sqrt(x^2) = x`` with ``y = 2`` is true for every x >= 0, and got "no solution"."""
    for lhs, rhs in pairs:
        difference = simplify(lhs - rhs)
        letters = {str(symbol) for symbol in difference.free_symbols}
        if letters and letters.isdisjoint(variables):
            # ``a x = a x + a`` holds for every x where a = 0.
            raise SolveServiceError("Whether it holds depends on another letter")
        if difference.is_zero or not bends(difference):
            continue
        if any(
            holds_over_a_stretch(difference, name) is not False
            for name in variables
            if Symbol(name) in difference.free_symbols
        ):
            raise SolveServiceError("True for some values, which no solution was found for")
        unknowns = [s for s in difference.free_symbols if str(s) in variables]
        # ``sqrt(x^2) = x + y`` holds over a stretch at y = 0 alone.
        if len(unknowns) > 1 or solveset(difference, unknowns[0], S.Reals) is not S.EmptySet:
            raise SolveServiceError("No solution was found, nor proven not to be there")
