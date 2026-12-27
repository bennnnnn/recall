"""What stands beside a formula's integral, sum, product, limit or derivative."""

from __future__ import annotations

import re

from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.symbols import BIG_OPERATORS, Unreadable, symbols_of
from app.services.solving import SolveServiceError

_JOINS = frozenset({"+", "-", r"\times", r"\cdot", "*", r"\div", "/"})


def operator_has_company(latex: str) -> bool:
    """Something stands beside it, as in ``3+\\int_{0}^{1}x\\,dx`` or ``2\\sum_{n=1}^{5}n``."""
    try:
        symbols = symbols_of(latex)
    except Unreadable:
        return _beside_as_typed(latex)
    if len(BIG_OPERATORS.intersection(symbols)) > 1:
        # Of a limit of a sum, the readers take the sum alone.
        return True
    if _lone_integral(symbols):
        return False
    if _beside(symbols):  # told before anything is worked out, which can take seconds
        return True
    try:
        operators = read_expression(latex).operators
    except (Unreadable, SolveServiceError) as error:
        # ``\\sum_{n=1}^{5}n+2`` can be read two ways: the calculator shows nothing, nor does this.
        return "inside or outside" in str(error)
    ends = [end for start, end in operators if start == 0]
    if symbols[0] == r"\lim" and ends and _is_a_constant(symbols[max(ends) :]):
        return False
    return bool(operators) and len(symbols) not in ends


def _is_a_constant(symbols: list[str]) -> bool:
    """The ``+1`` a limit's body stops at: inside or outside, the limit comes to the same."""
    return symbols[:1] in (["+"], ["-"]) and all(s in "+-" or s[0].isdigit() for s in symbols)


def _beside_as_typed(latex: str) -> bool:
    """The same where a word is not the calculator's: ``2\\lim_{x\\to 4}sqrt(x)``."""
    first = re.search(r"\\(?:int|sum|prod|lim)(?![a-z])", latex)
    if first is None:
        return False
    before = latex[: first.start()].rpartition("=")[2].strip()
    after_dx = re.search(r"d[a-z]\s*[-+*/]", latex[first.end() :])
    return bool(before) or (first[0] == r"\int" and after_dx is not None)


def _lone_integral(symbols: list[str]) -> bool:
    """One integral from its sign to its only ``dx``, told without working it out: a hard one
    takes seconds."""
    if symbols[:1] != [r"\int"] or symbols.count(r"\int") != 1:
        return False
    ends = [at for at, symbol in enumerate(symbols[:-1]) if symbol == "d"]
    return ends == [len(symbols) - 2] and symbols[-1].isalpha()


def _beside(symbols: list[str]) -> bool:
    """The same of a formula not read whole, as ``2\\int x^{2}\\,dx`` is not (its + C belongs to
    no one place): a factor or a term before the first operator, or a sign after an integral's
    ``dx``. ``y = \\int x\\,dx`` only names it."""
    first = next((at for at, symbol in enumerate(symbols) if symbol in BIG_OPERATORS), None)
    if first is None:
        return False
    named = max((at + 1 for at in range(first) if symbols[at] == "="), default=0)
    if first > named:
        return True
    depth = 0
    for at, symbol in enumerate(symbols[:-2]):
        depth += (symbol in ("{", "(")) - (symbol in ("}", ")"))
        if depth == 0 and symbol == "d" and symbols[at + 1].isalpha() and symbols[at + 2] in _JOINS:
            return symbols[first] == r"\int"
    return False
