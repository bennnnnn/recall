"""The math keyboard's LaTeX as a SymPy expression, every symbol of it or none.

The chat's readers look for a question inside a message and may pass over what stands around it;
on the calculator ``3 + ∫x dx`` answered as ``∫x dx`` is a wrong answer. This one is a grammar:
a symbol it has no rule for, or a draft two readers would take differently (``1 ÷ 2x``,
``∑ n + 1``), raises ``Unreadable`` and the page shows nothing. It builds SymPy objects itself,
so no text a user typed reaches ``eval``.
"""

from __future__ import annotations

import re
from contextlib import suppress
from functools import partial
from typing import Any, NamedTuple

import sympy as sp

from app.modules.math.calculator.functions import FUNCTIONS, INVERSES
from app.modules.math.calculator.numbers import (
    Needed,
    binomial_of,
    counted,
    defined,
    factorial_of,
    log_to,
    power_of,
    real_odd_roots,
    refuse_odd_roots,
    refuse_undefined_terms,
    surely,
)
from app.modules.math.calculator.operators import (
    definite,
    derivative,
    indefinite,
    limit_of,
    total,
)
from app.modules.math.calculator.symbols import Unreadable, in_bare_exponent, symbols_of
from app.services.solving import SolveServiceError

MAX_DEPTH = 24


_NUMBER = re.compile(r"\d|\.\d")
_GREEK = frozenset(
    "alpha beta gamma delta epsilon varepsilon zeta eta theta iota kappa lambda mu nu xi rho "
    "sigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi "
    "Omega".split()
)
# Functions of an angle, and those whose value is one, in radians.
_OF_ANGLE = frozenset({"sin", "cos", "tan", "cot", "sec", "csc"})
_GIVES_ANGLE = frozenset({"arcsin", "arccos", "arctan"})
_CLOSES = {"(": ")", "[": "]", r"\{": r"\}", r"\lfloor": r"\rfloor", r"\lceil": r"\rceil"}
_TIMES = frozenset({r"\times", r"\cdot", "*", "\u00d7", "\u00b7"})
_DIVIDES = frozenset({r"\div", "/", "÷"})
_OPENS = frozenset({"(", "[", "{"})
_BIG = frozenset({r"\int", r"\sum", r"\prod", r"\lim"})


class Reading(NamedTuple):
    value: Any
    # Shown with + C.
    antiderivative: bool
    # A letter stands for an unknown, whether or not it is left in the value (``x - x``).
    has_unknown: bool
    # ``sin(30)`` was read as 30°.
    bare_degrees: bool


def read_expression(latex: str) -> Reading:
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
        self.symbols = symbols_of(latex)
        self.at = 0
        self.depth = 0
        # Open integrals: inside one a `d` before a letter closes it.
        self.integrals = 0
        # What ∑, ∏, lim and ∫ range over, by name.
        self.bound: dict[str, Any] = {}
        self.antiderivatives = 0
        # Where each ∫, ∑, ∏, lim and d/dx starts and ends, its body included.
        self.operators: list[tuple[int, int]] = []
        self.needs: list[Needed] = []
        self.has_unknown = False
        self.bare_degrees = False

    def read(self) -> Reading:
        whole = self.peek() == r"\int"
        value = self.sum()
        if self.peek() is not None or value is None:
            raise Unreadable("left over")
        if self.antiderivatives and not (whole and self.antiderivatives == 1 and self.alone):
            raise Unreadable("an antiderivative inside a sum")  # its + C belongs to no one place
        return Reading(value, bool(self.antiderivatives), self.has_unknown, self.bare_degrees)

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
        value = self.term()
        terms = 1
        while self.peek() in ("+", "-"):
            value = value + self.added_term()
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

    def term(self) -> Any:
        """Its sign is its first factor's: ``-7 mod 3`` is 2, as the phone has it."""
        return self.product(self.signs())

    def added_term(self) -> Any:
        """After a + or -, which takes the whole term: ``5 - 7 mod 3`` is 4."""
        sign = -1 if self.take() == "-" else 1
        return sign * self.term()

    def product(self, sign: int = 1) -> Any:
        value = sign * self.power()
        # After a ÷ or a mod: ``1 ÷ 2x`` and ``7 mod 3x`` have two readings.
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
                value = value / self.divisor(self.signs() * self.power())
                divided = True
            elif symbol == r"\bmod":
                self.take()
                value = sp.Mod(value, self.divisor(self.signs() * self.power()))
                divided = True
            elif self.opens_factor():
                if divided:
                    raise Unreadable("1 ÷ 2x")  # half of x, or one over 2x
                if _NUMBER.match(symbol or "") or self.follows_number_fraction():
                    raise Unreadable("two numbers side by side")
                value = value * self.power()
            else:
                self.factors = factors
                return defined(value)
            factors += 1

    def follows_number_fraction(self) -> bool:
        """``7\\frac{1}{3}``: a mixed number, read whole by ``number``, never 7 times ⅓."""
        before = self.symbols[self.at - 1]
        return (
            self.peek() == r"\frac"
            and _NUMBER.match(before) is not None
            and self.at >= 2
            and not in_bare_exponent(self.symbols, self.at - 1)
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
        base = defined(self.atom())
        while True:
            symbol = self.peek()
            if symbol == "!":
                self.take()
                if self.peek() == "!":
                    raise Unreadable("a double factorial, or (3!)!")
                base = self.ways(base)
            elif symbol == r"\%":
                self.take()
                base = base / 100
            elif symbol == "^":
                if self.at_degrees():
                    self.at += 4
                    base = base * sp.pi / 180
                    continue
                self.take()
                # What follows ``2^{3}`` (``!``, another ``^``) could be of either: left over.
                return self.raised(base, self.exponent())
            else:
                return base

    def exponent(self) -> Any:
        """``{…}``, or typed bare one signed factor, grouping to the right: ``x^2^3`` is x⁸."""
        return self.group() if self.peek() == "{" else self.signs() * self.power()

    def at_degrees(self) -> bool:
        return self.symbols[self.at : self.at + 4] == ["^", "{", r"\circ", "}"]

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
            return self.chosen(self.group(), self.group())
        if symbol in ("P", "C") and self.peek() == "(":
            return self.choice(symbol)
        name = symbol.removeprefix("\\")
        if symbol.startswith("\\") and name in FUNCTIONS:
            return self.function(name)
        return self.letter(symbol)

    def number(self, digits: str) -> Any:
        if digits.endswith(".") or re.match(r"0\d", digits):
            raise Unreadable("still being typed, or no number")  # ``3.``, the 000 of ``10,000``
        value = sp.Rational(digits)
        ahead = self.symbols[self.at : self.at + 7]
        if (
            value.is_Integer
            and digits.isdigit()
            and len(ahead) == 7
            and ahead[0::3] == [r"\frac", "}", "}"]
            and ahead[1] == ahead[4] == "{"
            and ahead[2].isdigit()
            and ahead[5].isdigit()
            and not in_bare_exponent(self.symbols, self.at - 1)
        ):
            top, bottom = ahead[2], ahead[5]
            if top.startswith("0") or len(top) >= 3 or int(top) >= int(bottom):
                raise Unreadable("neither a mixed number nor a product")
            self.at += 7
            if self.peek() == "^" and not self.at_degrees():
                raise Unreadable("the power of which part")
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
        top, bottom = self.raw_group(), self.raw_group()
        # ``\frac{d}{dx}``, ``\frac{dy}{dx}``; the d of ``\frac{d}{2}`` is a letter.
        if top[:1] == bottom[:1] and top[0] in ("d", r"\partial") and _names_a_letter(bottom[1:2]):
            self.at = start + len(top) + 2
            value = self.differentiated(top)
            self.operators.append((start - 1, self.at))
            return value
        self.at = start
        top_value, bottom = self.group(), self.group()
        return top_value / self.divisor(bottom)

    # What SymPy may cancel is kept as it is read: whatever divides, has a power or a
    # factorial, or is a function's value goes through one of these.

    def divisor(self, value: Any) -> Any:
        if value == 0:
            raise Unreadable("over zero")
        self.needs.append(Needed(value, "nonzero"))
        return value

    def finite(self, value: Any) -> Any:
        self.needs.append(Needed(value, "number"))
        return value

    def ways(self, count: Any) -> Any:
        """``n!``"""
        self.needs.append(Needed(count, "count"))
        return factorial_of(count)

    def raised(self, base: Any, exponent: Any) -> Any:
        if exponent.could_extract_minus_sign():
            self.divisor(base)
        value = power_of(base, exponent)
        return value if exponent.is_nonnegative else self.finite(value)

    def root(self) -> Any:
        index = sp.Integer(2)
        if self.peek() == "[":
            self.take()
            index = self.sum()
            self.take("]")
        inside = self.group()
        if index.is_Integer and index % 2 and inside.is_real is not False and inside.is_negative:
            return -((-inside) ** (1 / index))
        return self.raised(inside, 1 / self.divisor(index))

    def function(self, name: str) -> Any:
        apply = FUNCTIONS[name]
        if name == "log" and self.peek() == "_":
            self.take()
            base = self.script()
            if base.is_positive is False or base == 1:
                raise Unreadable("no such log")
            self.needs.append(Needed(base, "positive"))
            self.divisor(self.finite(sp.log(base)))  # no base 0 or 1, also where it cancels
            apply = partial(log_to, base)
        raised = None
        if self.peek() == "^":
            self.take()
            raised = self.script()
            if raised == -1:
                if name not in INVERSES:
                    raise Unreadable("an inverse")
                apply, raised = INVERSES[name], None
        start = self.at
        argument = self.argument()
        if name in _OF_ANGLE and apply is FUNCTIONS[name]:
            argument = self.angle(argument, self.symbols[start : self.at])
        value = self.finite(apply(argument))
        if value.is_infinite:
            raise Unreadable("undefined")  # ln 0, tanh⁻¹ 1
        return value if raised is None else self.raised(value, raised)

    def angle(self, value: Any, written: list[str]) -> Any:
        """A numeric angle as the phone and the chat read it: a bare number is degrees
        (``sin(30)`` is ½), one with ° , π, rad or an inverse function says its unit. A sum or a
        root of plain numbers (``sin(1+1)``), or degrees beside a plain number, says none."""
        if not value.is_number or value == 0:
            return value
        bare = [symbol for symbol in written if symbol not in {*"()[]{}+-"}]
        if len(bare) == 1 and _NUMBER.match(bare[0]):
            self.bare_degrees = True
            return value * sp.pi / 180
        in_radians = r"\mathrm{rad}" in "".join(written)
        if r"\circ" in bare and not in_radians and not (value / sp.pi).is_rational:
            raise Unreadable("degrees and a plain number")
        if in_radians or not {r"\circ", r"\pi"}.isdisjoint(bare) or self.gives_angle(written):
            return value
        raise Unreadable("an angle in no unit")

    @staticmethod
    def gives_angle(written: list[str]) -> bool:
        """``arctan(1)`` or ``tan^{-1}(1)`` stands in it."""
        if any(symbol.removeprefix("\\") in _GIVES_ANGLE for symbol in written):
            return True
        return any(
            symbol.removeprefix("\\") in _OF_ANGLE
            and written[at + 1 : at + 6] == ["^", "{", "-", "1", "}"]
            for at, symbol in enumerate(written)
        )

    def argument(self) -> Any:
        """``(x)``, or without brackets the factors that follow: ``sin 2x``."""
        if self.peek() in ("(", "["):
            return self.bracket(self.take())
        value = self.signs() * self.power()
        while self.opens_factor() and self.peek() not in _BIG and self.peek() != "(":
            name = (self.peek() or "").removeprefix("\\")
            if name in FUNCTIONS:
                break
            value = value * self.power()
        return value

    def chosen(self, n: Any, r: Any) -> Any:
        value = self.finite(binomial_of(n, r))
        # SymPy has C(3, -1) = 0 and C(-1, 0) = 1.
        self.ways(r)
        self.ways(n)
        return value

    def choice(self, kind: str) -> Any:
        self.take("(")
        n = self.sum()
        self.take(",")
        r = self.sum()
        self.take(")")
        return self.chosen(n, r) * (factorial_of(r) if kind == "P" else 1)

    def letter(self, symbol: str) -> Any:
        name = symbol.removeprefix("\\")
        if symbol == r"\mathrm":
            word = "".join(self.raw_group())
            if word == "rad":
                return sp.Integer(1)
            if word not in ("i", "e"):
                raise Unreadable(word)
            if word == "i":
                return sp.I  # a bare i is a letter, as the chat reads it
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
        self.has_unknown = True
        return sp.Symbol(name, real=True)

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
        """An infinite one is an answer by itself, and no number to go on with."""
        start = self.at - 1
        value = self.operated(symbol)
        if value.is_infinite and (start > 0 or self.peek() is not None):
            raise Unreadable("∞ inside a calculation")
        return value

    def operated(self, symbol: str) -> Any:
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
        index = counted(name, low)
        before = len(self.needs)
        bracketed = self.peek() in _OPENS
        body = self.body(name, index, decline_rest=True)
        if symbol == r"\prod" and bracketed and self.factors > 1:
            raise Unreadable("inside or outside")  # ``∏ (n) · 2``
        refuse_odd_roots(body, index, low)
        self.settle(before, index, low, high)
        return total(body, index, low, high, product=symbol == r"\prod")

    def settle(self, before: int, index: Any, low: Any, high: Any) -> None:
        """A sum answers for what its own terms need; the rest is left to one around it."""
        since = self.needs[before:]
        own = [needed for needed in since if needed.value.has(index)]
        self.needs[before:] = [needed for needed in since if not needed.value.has(index)]
        around = [bound for bound in self.bound.values() if bound != index]
        if any(around and needed.value.has(*around) and not surely(needed) for needed in own):
            raise Unreadable("a term that may be no number")  # ``∑ ∑ (n-m)/(n-m)``
        refuse_undefined_terms(own, index, low, high)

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
        sign = self.signs()
        if self.peek() == r"\infty":
            self.take()
            point = sign * sp.oo
        else:
            point = sign * self.atom()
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
        return limit_of(real_odd_roots(self.body(name, var, decline_rest=False)), var, point, side)

    def body(self, name: str, var: Any, *, decline_rest: bool) -> Any:
        """What ∑, ∏, lim and d/dx act on: the term that follows, and the terms after it when
        they hold the variable too (``∑ n² + n``). A term without it may stand in or out
        (``∑ n + 1``): where that changes the answer the draft is declined."""
        outer = self.bound.get(name)
        self.bound[name] = var
        try:
            bracketed = self.peek() in _OPENS
            value = self.term()
            after = self.at
            if bracketed or self.peek() not in ("+", "-"):
                return value
            inside = value
            while self.peek() in ("+", "-"):
                term = self.added_term()
                if term.has(var):
                    inside, after = inside + term, self.at
                elif decline_rest:
                    raise Unreadable("inside or outside")
                else:
                    break
            self.at = after
            return inside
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
        start, inside, needed = self.at, self.antiderivatives, len(self.needs)
        body, name = self.integrand()
        var = sp.Symbol(name, real=True)
        outer = self.bound.get(name)
        if outer is not None and outer != var:
            # ``∑ₙ ∫ n dn``: this n is the integral's own, known only once its dn is reached.
            self.at, self.antiderivatives = start, inside
            del self.needs[needed:]
            self.bound[name] = var
            try:
                body, name = self.integrand()
            finally:
                self.bound[name] = outer
        if low is None:
            self.antiderivatives += 1
            return indefinite(body, var)
        refuse_odd_roots(body, var, low)
        return definite(body, var, low, high)

    def integrand(self) -> tuple[Any, str]:
        """What stands between ``∫`` and its ``dx``, and the variable that names."""
        self.integrals += 1
        # ``∫ dx`` integrates 1.
        body = sp.Integer(1) if self.differential() else self.sum()
        self.integrals -= 1
        name = self.differential()
        if name is None:
            raise Unreadable("no dx")
        self.at += 2
        if self.peek() in ("^", "!", r"\%"):
            raise Unreadable("a power of dx, or of the integral")
        return body, name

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
        bracketed = self.peek() in _OPENS
        body = self.body(name, var, decline_rest=True)
        if bracketed and self.factors > 1:
            raise Unreadable("inside or outside")  # ``d/dx (x²) · x``
        return derivative(body, var, order)


def _names_a_letter(symbols: list[str]) -> bool:
    return bool(symbols) and (symbols[0].isalpha() or symbols[0].removeprefix("\\") in _GREEK)


def _order(tokens: list[str]) -> int:
    """The order ``^{2}`` states; 1 for none."""
    bare = [symbol for symbol in tokens if symbol not in ("{", "}")]
    if not bare:
        return 1
    if len(bare) == 2 and bare[0] == "^" and bare[1] in ("2", "3", "4"):
        return int(bare[1])
    raise Unreadable("an order")
