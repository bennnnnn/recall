"""What stands beside a formula's integral, sum, product, limit or derivative."""

from __future__ import annotations

from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.symbols import Unreadable, symbols_of
from app.services.solving import SolveServiceError

_OPERATORS = frozenset({r"\int", r"\sum", r"\prod", r"\lim"})
_JOINS = frozenset({"+", "-", r"\times", r"\cdot", "*", r"\div", "/"})


def operator_has_company(latex: str) -> bool:
    """Something stands beside it, as in ``3+\\int_{0}^{1}x\\,dx`` or ``2\\sum_{n=1}^{5}n``."""
    try:
        symbols = symbols_of(latex)
    except Unreadable:
        return False
    try:
        operators = read_expression(latex).operators
    except (Unreadable, SolveServiceError):
        return _beside(symbols)
    return bool(operators) and (0, len(symbols)) not in operators


def _beside(symbols: list[str]) -> bool:
    """The same of a formula not read whole, as ``2\\int x^{2}\\,dx`` is not (its + C belongs to
    no one place): a factor or a term before the first operator, or a sign after an integral's
    ``dx``. ``y = \\int x\\,dx`` only names it."""
    first = next((at for at, symbol in enumerate(symbols) if symbol in _OPERATORS), None)
    if first is None:
        return False
    if first and "=" not in symbols[:first]:
        return True
    depth = 0
    for at, symbol in enumerate(symbols[:-2]):
        depth += (symbol in ("{", "(")) - (symbol in ("}", ")"))
        if depth == 0 and symbol == "d" and symbols[at + 1].isalpha() and symbols[at + 2] in _JOINS:
            return symbols[first] == r"\int"
    return False
