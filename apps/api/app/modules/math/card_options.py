"""The option of a practice card that says the server's answer in a form of its own.

A card's options are compared with the server's solve as values (``chat.quiz_values``): a
number, a few roots, a unit. Two kinds of answer are no value, and their cards were never
solved by the app though SymPy had the answer:

- An antiderivative. A card asking "Evaluate ∫ x cos x dx" over four of them: its learner
  picked x sin x - cos x + C, the reply wrote "Correct … the card's key was wrong, not you",
  worked it out below, and ended "Your pick was wrong" (kebede#141, round-2 live chat,
  2026-12-05). Each option is held to the answer by ``card_form``'s own rule for an
  antiderivative's other form (the same up to a constant, written as a finished answer).
- A factorisation. "What is the factored form of 2x² + 5x + 3?" over (2x + 3)(x + 1) and three
  other products: SymPy writes (x + 1)(2x + 3), the same factors in another order, so the card
  was left to the reply, which graded a wrong pick and never set the retry card (live chat,
  2026-12-08). An option holds when it is a product of the same factors: each factor the same
  polynomial, in any order, a sign moved between them ((2 - x)(3 - x) is (x - 2)(x - 3)), the
  same number in all; a number moved into a factor leaves it unfinished ((2x + 2)(x + 1) for
  2(x + 1)²).

A wrong pick is graded with what it works out to (``option_workings``): a factorisation
multiplied out, an antiderivative differentiated, beside the question's own. Told only that
"D" was wrong, a reply's one fix said "the signs inside the two brackets need to be
opposite" of (4x + 7)(x - 7), whose signs are; its slip is 4x² split as 4x · x (live chat,
2026-12-09).

For every other card (an expansion, a simplification) the form is the answer, and an option
equal in value but written otherwise ((x + 1)(x + 1) for "Expand (x + 1)²") answers nothing
(``card_form``). A factorisation is held only on a card that asks for one ("Factor …", "the
factored form of …"): a simplification written as a product (x(x + 1)) is as right expanded.
An option is named only when it is the one that holds and every option reads as the answer's
kind. Two options with the same factors are two right options ((2x - 1)(3x - 2) and
(3x - 2)(2x - 1) on one card, live chat, 2026-12-09): the card cannot stand
(``SEVERAL_HOLD``), and its practice is written again or left out (``quiz_check``).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import Any

import sympy

from app.modules.math.card_form import (
    CONSTANT,
    read_tex,
    same_antiderivative,
    server_antiderivative,
)
from app.modules.math.match.calculus import calc_op
from app.services.solving import SEVERAL_HOLD, VerifiedMathBlock


def _antiderivative(text: str) -> str | None:
    """``text`` without its $…$, when it is written with its constant of integration."""
    plain = text.replace("$", "").strip()
    return plain if CONSTANT.search(plain) else None


def option_holding(
    block: VerifiedMathBlock, options: Sequence[str], question: str = ""
) -> int | None:
    """The module's rule: the one option that is ``block``'s antiderivative, or its
    factorisation when ``question`` asks for one, or None."""
    answer = block.canonical_answer
    if not answer or len(options) < 2:
        return None
    if not block.antiderivative:
        # Only a factoring: a simplification's product (x(x + 1)) is as right expanded.
        return _factored_option(answer, options) if calc_op(question) == "factor" else None
    server = server_antiderivative(answer)
    if server is None:
        return None
    written = [_antiderivative(option) for option in options]
    if any(text is None or read_tex(CONSTANT.sub("", text)) is None for text in written):
        return None  # an option in words, or one with no constant, is no antiderivative
    holding = [
        index for index, text in enumerate(written) if text and same_antiderivative(text, server)
    ]
    return holding[0] if len(holding) == 1 else None


# A working this large is left out: simplifying it may outrun the card's budget.
_MAX_WORKING_OPS = 80


def option_workings(
    block: VerifiedMathBlock, options: Sequence[str], question: str = ""
) -> tuple[str | None, ...]:
    """What each option works out to, in words a reply may quote, where its slip shows:
    a factorisation multiplied out beside the question's expression ("multiplies out to
    $4 x^{2} - 21 x - 49$, not $4 x^{2} - 49$"; one that multiplies back is "not fully
    factored"), an antiderivative differentiated beside the integrand. None for an option
    it cannot read; () for any other card."""
    answer = block.canonical_answer
    if not answer:
        return ()
    if block.antiderivative:
        server = server_antiderivative(answer)
        if server is None or len(server.free_symbols) != 1:
            return ()
        (variable,) = server.free_symbols
        # A real variable, off the points ln|x| is undefined at: over a complex one, ln|x|
        # differentiates to re(x), im(x) and a Piecewise (review of #2969).
        real = sympy.Symbol(str(variable), real=True, nonzero=True)
        wanted = _derivative(server.subs(variable, real), real)
        if wanted is None:
            return ()
        return tuple(_differentiated(option, variable, real, wanted) for option in options)
    if calc_op(question) != "factor":
        return ()
    factored = read_tex(answer, evaluate=False)
    if factored is None:
        return ()
    wanted, factors = sympy.expand(factored), _factors(factored)
    return tuple(_multiplied_out(option, wanted, factors) for option in options)


def _multiplied_out(option: str, wanted: Any, factors: Factors | None) -> str | None:
    """None for the option that is the server's factorisation (``_factored_option``)."""
    expr = read_tex(option, evaluate=False)
    if expr is None or (factors is not None and _factors(expr) == factors):
        return None
    if sympy.count_ops(expr) > _MAX_WORKING_OPS:
        return None
    product = sympy.expand(expr)
    if sympy.simplify(product - wanted) == 0:
        return f"multiplies out to ${_tex(wanted)}$ too, but is not fully factored"
    return f"multiplies out to ${_tex(product)}$, not ${_tex(wanted)}$"


def _differentiated(option: str, variable: Any, real: Any, wanted: Any) -> str | None:
    text = _antiderivative(option)
    expr = read_tex(CONSTANT.sub("", text)) if text is not None else None
    if expr is None or expr.free_symbols - {variable}:
        return None
    derivative = _derivative(expr.subs(variable, real), real)
    if derivative is None or sympy.simplify(derivative - wanted) == 0:
        return None
    return f"differentiates to ${_tex(derivative)}$, not ${_tex(wanted)}$"


def _derivative(expr: Any, variable: Any) -> Any | None:
    """``expr`` differentiated and simplified, or None: one too large to simplify in a card's
    budget (``_MAX_WORKING_OPS``), or one that is no plain function of a real variable."""
    slope = sympy.diff(expr, variable)
    if sympy.count_ops(slope) > _MAX_WORKING_OPS:
        return None
    simple = sympy.simplify(slope)
    if simple.has(sympy.re, sympy.im, sympy.Piecewise, sympy.Derivative):
        return None
    return simple


def _tex(expr: Any) -> str:
    """``expr`` as LaTeX a reply quotes: \\cos {x}, not \\cos{\\left(x \\right)}."""
    return str(sympy.latex(expr, fold_func_brackets=True))


# A product's factors (each polynomial, its sign out, and how many times) and its number.
Factors = tuple[Counter[Any], Any]


def _factors(expr: Any) -> Factors | None:
    """``expr`` as a product: each factor with a letter in it as its polynomial, its sign
    taken out, counted, and the number they all multiply to; None for no product of two or
    more ("2x² + 5x + 3", "x + 1")."""
    counted: Counter[Any] = Counter()
    number: Any = sympy.Integer(1)
    for part in _parts(expr):
        base, power = part.as_base_exp()
        if not base.free_symbols:
            number *= part.doit()
            continue
        if not (power.is_Integer and power > 0):
            return None
        polynomial = sympy.expand(base.doit())
        if polynomial.could_extract_minus_sign():
            polynomial = -polynomial
            number *= (-1) ** power
        counted[polynomial] += int(power)
    number = sympy.nsimplify(number)
    # (x + 1)² is a product of two; x + 1 and 2x² + 5x + 3 are none.
    if not counted or sum(counted.values()) + (number != 1) < 2:
        return None
    return counted, number


def _parts(expr: Any) -> list[Any]:
    """The factors of a product as written, nested products opened."""
    if isinstance(expr, sympy.Mul):
        return [part for arg in expr.args for part in _parts(arg)]
    return [expr]


def _factored_option(answer: str, options: Sequence[str]) -> int | None:
    """The one option written as the server's factorisation (the module docstring)."""
    # As written, as the options are: evaluated, SymPy moves the 2 of 2(x - 3)(x + 3) into a
    # factor, and the unfinished (2x - 6)(x + 3) would hold (review of #2960).
    server = read_tex(answer, evaluate=False)
    wanted = _factors(server) if server is not None else None
    if wanted is None:
        return None
    written = [read_tex(option, evaluate=False) for option in options]
    if any(expr is None for expr in written):
        return None  # an option in words is no factorisation
    holding = [index for index, expr in enumerate(written) if _factors(expr) == wanted]
    if len(holding) > 1:
        # The same factors in two orders: two right options, so the card cannot stand
        # (live chat, 2026-12-09: (2x - 1)(3x - 2) and (3x - 2)(2x - 1) on one card).
        return SEVERAL_HOLD
    return holding[0] if holding else None
