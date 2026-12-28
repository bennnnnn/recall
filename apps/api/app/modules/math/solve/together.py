"""Equations solved together over the reals: the one solver behind a system sent in chat and one
typed on the calculator page."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Literal

from sympy import (
    Abs,
    Dummy,
    Eq,
    Function,
    Poly,
    Pow,
    S,
    Symbol,
    exp,
    expand_complex,
    expand_log,
    groebner,
    im,
    linear_eq_to_matrix,
    log,
    nsimplify,
    simplify,
    solve,
    solveset,
    together,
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
    if any(side.free_symbols - set(unknowns) for side in sides):
        _refuse_special_values(pairs, unknowns)
        # ``x + y = (sqrt(a))^2`` is a only where a >= 0, and ``a^2/a`` where a is not 0.
        if not all(s.is_polynomial(*s.free_symbols - set(unknowns)) for s in (*sides, *written)):
            raise SolveServiceError("True only for some values of another letter")
    if complex_solutions and not all(side.is_polynomial(*unknowns) for side in (*sides, *written)):
        # ``e^x = 1`` is true at every 2 pi n i, and ``solve()`` gives 0.
        raise SolveServiceError("Complex solutions are all known of polynomials alone")
    _refuse_mixed_letters(pairs, unknowns)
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
    # An unknown left out of a solution (``x = 0`` with ``xy = 0``) can be anything.
    family = any(
        len(sol) < len(unknowns) or any(v.free_symbols & set(unknowns) for v in sol.values())
        for sol in kept
    )
    if (family or not kept) and any(_has_an_odd_root(lhs - rhs) for lhs, rhs in pairs):
        raise SolveServiceError("An odd root's real solutions may be missing")
    if not kept:
        return Together("none_real")
    if family:
        if not complex_solutions and not all(map(_is_real_family, _values(kept))):
            raise SolveServiceError("Solutions that may not be real")
        for sol in () if complex_solutions else kept:
            _refuse_a_part(written, sol)
        return Together("infinite", kept)
    _refuse_a_stretch(pairs, unknowns, kept)
    if any(simplify((lhs - rhs).subs(sol)) != 0 for lhs, rhs in pairs for sol in kept):
        raise SolveServiceError("A solution that does not fit the equations")
    return Together("finite", kept)


def _refuse_special_values(pairs: list[tuple[Any, Any]], unknowns: list[Any]) -> None:
    """Raise unless there is one solution whatever the other letters are: ``a x = 0`` gives x = 0,
    and any x where a = 0; ``x = 1`` with ``x = a`` has none but at a = 1. ``x + y = a`` with
    ``x - y = b`` has the one, always."""
    try:
        coefficients, _ = linear_eq_to_matrix([lhs - rhs for lhs, rhs in pairs], unknowns)
    except NonlinearError as exc:
        raise SolveServiceError("Its solutions depend on another letter") from exc
    always = not coefficients.free_symbols and coefficients.rank() == len(unknowns) == len(pairs)
    if not always:
        raise SolveServiceError("Its solutions depend on another letter")


def _refuse_mixed_letters(pairs: list[tuple[Any, Any]], unknowns: list[Any]) -> None:
    """Raise where an unknown is both in an exponent or a logarithm and outside it: ``y = 2^x``
    meets ``y = x + 1`` twice, and ``solve()`` gives one. A row that is only powers
    (``2^(x+y) = 8``) or only logarithms (``ln x + ln y = 1``) has none once it is undone."""
    inside: set[Any] = set()
    outside: set[Any] = set()
    for lhs, rhs in pairs:
        if _undone(lhs, rhs, unknowns):
            outside |= lhs.free_symbols | rhs.free_symbols
            continue
        difference = lhs - rhs
        nodes = {node for node in difference.atoms(Pow, exp) if node.exp.free_symbols}
        for node in nodes:
            inside |= node.exp.free_symbols
            outside |= node.base.free_symbols
        logs = difference.atoms(log)
        inside |= set().union(*(call.free_symbols for call in logs))
        outside |= difference.xreplace({node: Dummy() for node in nodes | logs}).free_symbols
    if inside & outside & set(unknowns):
        raise SolveServiceError("More solutions than are found")


def _undone(lhs: Any, rhs: Any, unknowns: list[Any]) -> bool:
    """Whether the row is one of polynomials once logarithms are taken, or powers of e."""
    if all(expand_log(log(side), force=True).is_polynomial(*unknowns) for side in (lhs, rhs)):
        return True
    left = (lhs - rhs).xreplace({call: Dummy() for call in (lhs - rhs).atoms(log)})
    return not left.free_symbols & set(unknowns)


def _refuse_a_stretch(
    pairs: list[tuple[Any, Any]], unknowns: list[Any], kept: list[dict[Any, Any]]
) -> None:
    """Raise unless the points ``solve()`` gives are shown to be all of them. Of
    ``(x + 1) sqrt(x^2) = (x + 1) x`` with ``y = 2`` it gives x = -1 alone, though every x >= 0
    solves it. The rows with no root, absolute value or logarithm settle it: they have a few
    solutions of their own, or leave the others one unknown to be read along. The root or the
    logarithm of a lone unknown is an unknown itself: ``sqrt(x) + sqrt(y) = 5`` hides nothing."""
    differences = [simplify(lhs - rhs) for lhs, rhs in pairs]
    if any(map(_has_an_odd_root, differences)):
        if not _all_without_roots(differences, unknowns, kept):
            raise SolveServiceError("More solutions than were found")
        return
    bent = [difference for difference in differences if _hides_a_stretch(difference)]
    plain = [d for d in differences if not _hides_a_stretch(d) and not d.is_zero]
    if not bent:
        return
    alone = solve(plain, unknowns, dict=True) if plain else []
    if alone and all(len(s) == len(unknowns) and not _free(s) for s in alone):
        return
    for left in unknowns:
        others = [unknown for unknown in unknowns if unknown != left]
        found = solve(plain, others, dict=True) if others and plain else [{}]
        if len(found) != 1 or len(found[0]) != len(others) or _free(found[0]) - {left}:
            continue
        if all(holds_over_a_stretch(d.subs(found[0]), str(left)) is False for d in bent):
            return
    if not _all_without_roots(differences, unknowns, kept):
        raise SolveServiceError("More solutions than were found")


def _all_without_roots(
    differences: list[Any], unknowns: list[Any], kept: list[dict[Any, Any]]
) -> bool:
    """Whether ``kept`` is every real solution, by the polynomials the rows are once each root has
    a letter of its own: ``sqrt(x+y) = 3`` is ``r = 3`` with ``r^2 = x+y``. When those have only a
    few solutions, the real ones with no even root below 0 are the rows' own."""
    named: dict[Any, Any] = {}
    even: list[Any] = []
    rows: list[Any] = []
    for node in {node for difference in differences for node in _roots(difference)}:
        base, exponent = (node.args[0] ** 2, S.Half) if isinstance(node, Abs) else node.args
        if not exponent.is_Rational or not base.is_polynomial(*unknowns):
            return False
        named[node] = root = Dummy()
        rows.append(root**exponent.q - base**exponent.p)
        if exponent.q % 2 == 0:
            even.append(root)
    rows += [difference.xreplace(named) for difference in differences]
    rows = [together(row).as_numer_denom()[0] for row in rows if not row.is_zero]
    letters = [*named.values(), *unknowns]
    if not all(row.is_polynomial(*letters) for row in rows):
        return False
    if not groebner(rows, *letters, order="grevlex").is_zero_dimensional:
        return False
    for point in solve(rows, letters, dict=True):
        if len(point) < len(letters):
            return False
        if not all(map(_may_be_real, point.values())) or any(
            simplify(point[root]).is_negative for root in even
        ):
            continue
        if not any(all(simplify(sol[u] - point[u]) == 0 for u in unknowns) for sol in kept):
            return False
    return True


def _roots(difference: Any) -> set[Any]:
    """Each root and absolute value in it."""
    return {n for n in difference.atoms(Pow, Abs) if isinstance(n, Abs) or not n.exp.is_integer}


def _has_an_odd_root(difference: Any) -> bool:
    """``x^(2/3) = 4`` is true at -8 too, where ``solve()`` takes a complex root and gives 8."""
    return any(
        root.base.free_symbols and root.exp.is_Rational and root.exp.q % 2
        for root in _roots(difference)
        if isinstance(root, Pow)
    )


def _hides_a_stretch(difference: Any) -> bool:
    calls = difference.atoms(log)
    roots = _roots(difference)
    insides = [call.args[0] for call in calls] + [root.args[0] for root in roots]
    return difference.has(Abs) or any(
        inside.free_symbols and not inside.is_Symbol for inside in insides
    )


def _free(solution: dict[Any, Any]) -> set[Any]:
    return set().union(*(value.free_symbols for value in solution.values()))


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
