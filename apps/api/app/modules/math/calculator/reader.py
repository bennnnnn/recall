"""The math keyboard's LaTeX as a SymPy expression, every symbol of it or none.

The chat's readers look for a question inside a message and may pass over what stands around it;
on the calculator ``3 + ∫x dx`` answered as ``∫x dx`` is a wrong answer. This one is a grammar:
a symbol it has no rule for, or a draft two readers would take differently (``1 ÷ 2x``,
``∑ n + 1``), raises ``Unreadable`` and the page shows nothing. It builds SymPy objects itself,
so no text a user typed reaches ``eval``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import suppress
from functools import partial
from typing import Any

import sympy as sp

from app.modules.math.calculator.operators import (
    definite,
    derivative,
    indefinite,
    limit_of,
    total,
)
from app.services.solving import SolveServiceError

MAX_DEPTH = 24
# Past these a power, a factorial or a sum holds a worker for its whole time limit.
_MAX_EXPONENT = 400
_MAX_FACTORIAL = 500


class Unreadable(SolveServiceError):
    """No one reading of the draft."""


_TOKEN = re.compile(
    r"\s+|\\(?:left|right|displaystyle|limits)(?![A-Za-z])|\\[,;:! ]|\$"
    r"|(\\[A-Za-z]+|\\[{}%]|\d+(?:\.\d*)?|\.\d+|.)",
    re.DOTALL,
)
_NUMBER = re.compile(r"\d|\.\d")
_GREEK = frozenset(
    "alpha beta gamma delta epsilon varepsilon zeta eta theta iota kappa lambda mu nu xi rho "
    "sigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi "
    "Omega".split()
)
_FUNCTIONS: dict[str, Callable[[Any], Any]] = {
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "cot": sp.cot,
    "sec": sp.sec,
    "csc": sp.csc,
    "arcsin": sp.asin,
    "arccos": sp.acos,
    "arctan": sp.atan,
    "sinh": sp.sinh,
    "cosh": sp.cosh,
    "tanh": sp.tanh,
    "coth": sp.coth,
    "sech": sp.sech,
    "csch": sp.csch,
    "ln": sp.log,
    "log": lambda x: sp.log(x, 10),
    "exp": sp.exp,
}
_INVERSES: dict[str, Callable[[Any], Any]] = {
    "sin": sp.asin,
    "cos": sp.acos,
    "tan": sp.atan,
    "cot": sp.acot,
    "sec": sp.asec,
    "csc": sp.acsc,
    "sinh": sp.asinh,
    "cosh": sp.acosh,
    "tanh": sp.atanh,
}


def _log_to(base: Any, value: Any) -> Any:
    return sp.log(value, base)


_CLOSES = {"(": ")", "[": "]", r"\{": r"\}", r"\lfloor": r"\rfloor", r"\lceil": r"\rceil"}
_TIMES = frozenset({r"\times", r"\cdot", "*", "\u00d7", "\u00b7"})
_DIVIDES = frozenset({r"\div", "/", "÷"})
_BIG = frozenset({r"\int", r"\sum", r"\prod", r"\lim"})


def read_expression(latex: str) -> tuple[Any, bool]:
    """The draft's value and whether it is an antiderivative, to be shown with + C."""
    return _Reader(latex).read()


def operator_has_company(latex: str) -> bool:
    """Whether something stands beside the draft's integral, sum, product, limit or
    derivative: ``3+\\int_{0}^{1}x\\,dx``, ``2\\sum_{n=1}^{5}n``. False when not read whole."""
    reader = _Reader(latex)
    with suppress(Unreadable, SolveServiceError):
        reader.read()
        return bool(reader.operators) and (0, len(reader.symbols)) not in reader.operators
    return False


class _Reader:
    def __init__(self, latex: str) -> None:
        self.symbols = [found.group(1) for found in _TOKEN.finditer(latex) if found.group(1)]
        self.at = 0
        self.depth = 0
        # Open integrals: inside one a `d` before a letter closes it.
        self.integrals = 0
        # What ∑, ∏, lim and ∫ range over, by name.
        self.bound: dict[str, Any] = {}
        self.antiderivatives = 0
        # Where each ∫, ∑, ∏, lim and d/dx starts and ends, its body included.
        self.operators: list[tuple[int, int]] = []

    def read(self) -> tuple[Any, bool]:
        whole = self.peek() == r"\int"
        value = self.sum()
        if self.peek() is not None or value is None:
            raise Unreadable("left over")
        if self.antiderivatives and not (whole and self.antiderivatives == 1 and self.alone):
            raise Unreadable("an antiderivative inside a sum")  # its + C belongs to no one place
        return value, bool(self.antiderivatives)

    # Tokens.

    def peek(self, ahead: int = 0) -> str | None:
        at = self.at + ahead
        return self.symbols[at] if at < len(self.symbols) else None

    def take(self, expected: str | None = None) -> str:
        symbol = self.peek()
        if symbol is None or (expected is not None and symbol != expected):
            raise Unreadable(f"expected {expected}, found {symbol}")
        self.at += 1
        return symbol

    def group(self) -> Any:
        """``{…}`` holding one expression."""
        self.take("{")
        value = self.sum()
        self.take("}")
        return value

    def raw_group(self) -> list[str]:
        """The tokens of ``{…}``, unread."""
        self.take("{")
        start, depth = self.at, 1
        while depth:
            symbol = self.take()
            depth += (symbol == "{") - (symbol == "}")
        return self.symbols[start : self.at - 1]

    # Sums and products.

    def sum(self) -> Any:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise Unreadable("too deep")
        start = self.at
        sign = self.signs()
        value = sign * self.product()
        terms = 1
        while self.peek() in ("+", "-"):
            sign = self.signs()
            value = value + sign * self.product()
            terms += 1
        # An antiderivative that is the draft's one term: nothing before, beside or after it.
        self.alone = terms == 1 and start == 0 and self.symbols[0] == r"\int" and self.factors == 1
        self.depth -= 1
        return value

    def signs(self) -> int:
        sign = 1
        while self.peek() in ("+", "-"):
            sign = -sign if self.take() == "-" else sign
        return sign

    def product(self) -> Any:
        value = self.power()
        divided = False
        factors = 1
        while True:
            symbol = self.peek()
            if symbol in _TIMES:
                self.take()
                value = value * self.signs() * self.power()
                divided = False
            elif symbol in _DIVIDES:
                self.take()
                value = value / (self.signs() * self.power())
                divided = True
            elif symbol == r"\bmod":
                self.take()
                value = sp.Mod(value, self.power())
                divided = False
            elif self.opens_factor():
                if divided:
                    raise Unreadable("1 ÷ 2x")  # half of x, or one over 2x
                if _NUMBER.match(symbol or "") or self.follows_number_fraction():
                    raise Unreadable("two numbers side by side")
                value = value * self.power()
            else:
                self.factors = factors
                return value
            factors += 1

    def follows_number_fraction(self) -> bool:
        """``7\\frac{1}{3}``: a mixed number, read whole by ``number``, never 7 times ⅓."""
        before = self.symbols[self.at - 1]
        return (
            self.peek() == r"\frac"
            and _NUMBER.match(before) is not None
            and self.at >= 2
            and (self.symbols[self.at - 2] != "^")
        )

    def opens_factor(self) -> bool:
        symbol = self.peek()
        if symbol is None or symbol in {
            ")",
            "]",
            "}",
            r"\}",
            "|",
            ",",
            "+",
            "-",
            r"\rfloor",
            r"\rceil",
        }:
            return symbol == "|" and not self.bars
        if symbol == "d" and self.integrals and self.differential() is not None:
            return False
        return (
            _NUMBER.match(symbol) is not None
            or symbol.isalpha()
            or symbol in {"(", "[", "{"}
            or (symbol.startswith("\\") and symbol not in _TIMES | _DIVIDES | {r"\bmod", r"\to"})
        )

    # Powers and what stands after an atom.

    def power(self) -> Any:
        base = self.atom()
        while True:
            symbol = self.peek()
            if symbol == "!":
                self.take()
                base = _factorial(base)
            elif symbol == r"\%":
                self.take()
                base = base / 100
            elif symbol == "^":
                if self.symbols[self.at : self.at + 4] == ["^", "{", r"\circ", "}"]:
                    self.at += 4
                    base = base * sp.pi / 180
                    continue
                self.take()
                base = _power(base, self.script())
            else:
                return base

    def script(self) -> Any:
        """What ``^`` or ``_`` holds: a group, or one symbol."""
        return self.group() if self.peek() == "{" else self.atom()

    # Atoms.

    bars = 0
    alone = False
    factors = 1

    def atom(self) -> Any:
        symbol = self.take()
        if _NUMBER.match(symbol):
            return self.number(symbol)
        if symbol in _CLOSES or symbol == "{":
            return self.bracket(symbol)
        if symbol == "|":
            self.bars += 1
            value = self.sum()
            self.bars -= 1
            self.take("|")
            return sp.Abs(value)
        if symbol in _BIG:
            start = self.at - 1
            value = self.big(symbol)
            self.operators.append((start, self.at))
            return value
        if symbol == r"\frac":
            return self.fraction()
        if symbol == r"\sqrt":
            return self.root()
        if symbol == r"\binom":
            return _binomial(self.group(), self.group())
        if symbol in ("P", "C") and self.peek() == "(":
            return self.choice(symbol)
        name = symbol.removeprefix("\\")
        if symbol.startswith("\\") and name in _FUNCTIONS:
            return self.function(name)
        return self.letter(symbol)

    def number(self, digits: str) -> Any:
        value = sp.Rational(digits.rstrip(".") if digits.endswith(".") else digits)
        ahead = self.symbols[self.at : self.at + 7]
        if (
            value.is_Integer
            and digits.isdigit()
            and len(ahead) == 7
            and ahead[0::3] == [r"\frac", "}", "}"]
            and ahead[1] == ahead[4] == "{"
            and ahead[2].isdigit()
            and ahead[5].isdigit()
        ):
            top, bottom = ahead[2], ahead[5]
            if top.startswith("0") or len(top) >= 3 or int(top) >= int(bottom):
                raise Unreadable("neither a mixed number nor a product")
            self.at += 7
            return value + sp.Rational(int(top), int(bottom))
        return value

    def bracket(self, opened: str) -> Any:
        bars, self.bars = self.bars, 0
        value = self.sum()
        self.take("}" if opened == "{" else _CLOSES[opened])
        self.bars = bars
        if opened == r"\{":
            raise Unreadable("a set")
        if opened == r"\lfloor":
            return sp.floor(value)
        return sp.ceiling(value) if opened == r"\lceil" else value

    def fraction(self) -> Any:
        start = self.at
        top = self.raw_group()
        if top and top[0] in ("d", r"\partial"):
            value = self.differentiated(top)
            self.operators.append((start - 1, self.at))
            return value
        self.at = start
        top_value, bottom = self.group(), self.group()
        if bottom == 0:
            raise Unreadable("over zero")
        return top_value / bottom

    def root(self) -> Any:
        index = sp.Integer(2)
        if self.peek() == "[":
            self.take()
            index = self.sum()
            self.take("]")
        inside = self.group()
        if index == 0:
            raise Unreadable("a zeroth root")
        if index.is_Integer and index % 2 and inside.is_real is not False and inside.is_negative:
            return -((-inside) ** (1 / index))
        return inside ** (1 / index)

    def function(self, name: str) -> Any:
        apply = _FUNCTIONS[name]
        if name == "log" and self.peek() == "_":
            self.take()
            base = self.script()
            if base.is_positive is False or base == 1:
                raise Unreadable("no such log")
            apply = partial(_log_to, base)
        raised = None
        if self.peek() == "^":
            self.take()
            raised = self.script()
            if raised == -1:
                if name not in _INVERSES:
                    raise Unreadable("an inverse")
                apply, raised = _INVERSES[name], None
        value = apply(self.argument())
        return value if raised is None else _power(value, raised)

    def argument(self) -> Any:
        """``(x)``, or without brackets the factors that follow: ``sin 2x``."""
        if self.peek() in ("(", "["):
            return self.bracket(self.take())
        value = self.signs() * self.power()
        while self.opens_factor() and self.peek() not in _BIG and self.peek() != "(":
            name = (self.peek() or "").removeprefix("\\")
            if name in _FUNCTIONS:
                break
            value = value * self.power()
        return value

    def choice(self, kind: str) -> Any:
        self.take("(")
        n = self.sum()
        self.take(",")
        r = self.sum()
        self.take(")")
        return _binomial(n, r) * (_factorial(r) if kind == "P" else 1)

    def letter(self, symbol: str) -> Any:
        name = symbol.removeprefix("\\")
        if symbol == r"\mathrm":
            word = "".join(self.raw_group())
            if word == "rad":
                return sp.Integer(1)
            if word not in ("i", "e"):
                raise Unreadable(word)
            name = word
        elif symbol == r"\pi":
            return sp.pi
        elif symbol.startswith("\\") and name not in _GREEK:
            raise Unreadable(symbol)
        elif not symbol.startswith("\\") and not (symbol.isalpha() and symbol.isascii()):
            raise Unreadable(symbol)
        if name in ("f", "g", "h") and self.peek() == "(":
            raise Unreadable("a function nobody defined")
        if self.peek() == "_":
            self.take()
            name = f"{name}_{{{''.join(self.raw_group()) if self.peek() == '{' else self.take()}}}"
        if self.peek() == "'" or self.symbols[self.at : self.at + 3] == ["^", "{", r"\prime"]:
            raise Unreadable("a prime")
        if name in self.bound:
            return self.bound[name]
        if name == "e":
            return sp.E
        return sp.I if name == "i" else sp.Symbol(name, real=True)

    # ∫ ∑ ∏ lim and d/dx.

    def differential(self) -> str | None:
        """The variable of a ``dx`` that stands here; its tokens are ``d`` and one letter."""
        after = self.peek(1)
        if self.peek() != "d" or after is None:
            return None
        name = after.removeprefix("\\")
        known = name in _GREEK if after.startswith("\\") else after.isalpha()
        return name if known else None

    def big(self, symbol: str) -> Any:
        if symbol == r"\int":
            return self.integral()
        self.take("_")
        self.take("{")
        name = self.variable()
        if symbol == r"\lim":
            return self.limit(name)
        self.take("=")
        low = self.sum()
        self.take("}")
        self.take("^")
        high = self.bound_value()
        index = sp.Symbol(name, integer=True)
        body = self.body(name, index, decline_rest=True)
        return total(body, index, low, high, product=symbol == r"\prod")

    def variable(self) -> str:
        symbol = self.take()
        name = symbol.removeprefix("\\")
        if not (name in _GREEK if symbol.startswith("\\") else symbol.isalpha()):
            raise Unreadable(symbol)
        return name

    def bound_value(self) -> Any:
        """A limit's point or a bound, which alone may be ∞."""
        braced = self.peek() == "{"
        if braced:
            self.take()
        start = self.at
        sign = self.signs()
        if self.peek() == r"\infty":
            self.take()
            value = sign * sp.oo
        elif braced:
            self.at = start
            value = self.sum()
        else:
            value = sign * self.atom()
        if braced:
            self.take("}")
        return value

    def limit(self, name: str) -> Any:
        self.take(r"\to")
        start = self.at
        sign = self.signs()
        if self.peek() == r"\infty":
            self.take()
            point = sign * sp.oo
        else:
            self.at = start
            point = sign * self.atom() if sign == 1 else self.negative_point()
        side = "+-"
        if self.peek() == "^":
            self.take()
            braced = self.peek() == "{"
            if braced:
                self.take()
            side = self.take()
            if side not in "+-":
                raise Unreadable("a side")
            if braced:
                self.take("}")
        self.take("}")
        var = sp.Symbol(name, real=True)
        return limit_of(self.body(name, var, decline_rest=False), var, point, side)

    def negative_point(self) -> Any:
        return self.signs() * self.atom()

    def body(self, name: str, var: Any, *, decline_rest: bool) -> Any:
        """What ∑, ∏, lim and d/dx act on: the term that follows, and the terms after it when
        they hold the variable too (``∑ n² + n``). A term without it may stand in or out
        (``∑ n + 1``): where that changes the answer the draft is declined."""
        outer = self.bound.get(name)
        self.bound[name] = var
        try:
            bracketed = self.peek() == "("
            value = self.signs() * self.product()
            after = self.at
            if bracketed or self.peek() not in ("+", "-"):
                return value
            rest = self.sum()
            if rest.has(var):
                return value + rest
            if decline_rest:
                raise Unreadable("inside or outside")
            self.at = after
            return value
        finally:
            if outer is None:
                del self.bound[name]
            else:
                self.bound[name] = outer

    def integral(self) -> Any:
        low = high = None
        for _ in range(2):
            if self.peek() == "_" and low is None:
                self.take()
                low = self.bound_value()
            elif self.peek() == "^" and high is None:
                self.take()
                high = self.bound_value()
        if (low is None) != (high is None):
            raise Unreadable("half a bound")
        self.integrals += 1
        # ``∫ dx`` integrates 1.
        body = sp.Integer(1) if self.differential() else self.sum()
        self.integrals -= 1
        name = self.differential()
        if name is None:
            raise Unreadable("no dx")
        self.at += 2
        var = sp.Symbol(name, real=True)
        if low is None:
            self.antiderivatives += 1
            return indefinite(body, var)
        return definite(body, var, low, high)

    def differentiated(self, top: list[str]) -> Any:
        """``\\frac{d}{dx}``, ``\\frac{d^{2}}{dx^{2}}``, ``\\frac{\\partial}{\\partial x}``."""
        order = _order(top[1:])
        bottom = [symbol for symbol in self.raw_group() if symbol not in ("{", "}")]
        if len(bottom) < 2 or bottom[0] != top[0] or _order(bottom[2:]) != order:
            raise Unreadable("a derivative")
        name = bottom[1].removeprefix("\\")
        if not (name in _GREEK or (len(name) == 1 and name.isalpha())):
            raise Unreadable("a derivative")
        var = sp.Symbol(name, real=True)
        return derivative(self.body(name, var, decline_rest=True), var, order)


def _order(tokens: list[str]) -> int:
    """The order ``^{2}`` states; 1 for none."""
    bare = [symbol for symbol in tokens if symbol not in ("{", "}")]
    if not bare:
        return 1
    if len(bare) == 2 and bare[0] == "^" and bare[1] in ("2", "3", "4"):
        return int(bare[1])
    raise Unreadable("an order")


def _power(base: Any, exponent: Any) -> Any:
    if base.is_number and exponent.is_number:
        if abs(sp.N(exponent)) > _MAX_EXPONENT or (base == 0 and exponent <= 0):
            raise Unreadable("a power")
    elif exponent.is_Integer and abs(exponent) > 60:
        raise Unreadable("a power")
    # The cube root of -8 is -2, the root a student means, not SymPy's complex one.
    if exponent.is_Rational and exponent.q % 2 and exponent.q > 1 and base.is_negative:
        return (-1) ** exponent.p * (-base) ** exponent
    return base**exponent


def _factorial(value: Any) -> Any:
    if value.is_number and not (value.is_Integer and 0 <= value <= _MAX_FACTORIAL):
        raise Unreadable("a factorial")
    return sp.factorial(value)


def _binomial(n: Any, r: Any) -> Any:
    if (
        n.is_number
        and r.is_number
        and not (n.is_Integer and r.is_Integer and 0 <= r <= n <= _MAX_FACTORIAL)
    ):
        raise Unreadable("a choice")
    if r.is_Integer and not n.is_number:
        return sp.expand_func(sp.ff(n, r) / sp.factorial(r))
    return sp.binomial(n, r)
