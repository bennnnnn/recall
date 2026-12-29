"""A draft as its symbols: a command, a number, a letter, a sign."""

from __future__ import annotations

import re

from app.modules.math.solve.typed_fractions import group_divided_fractions
from app.services.solving import SolveServiceError
from app.services.text.script_runs import fold_subscript_runs, fold_superscript_runs

FUNCTION_NAMES = (
    "sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh",
    "tanh", "coth", "sech", "csch", "ln", "log", "exp",
)  # fmt: skip
GREEK = frozenset(
    "alpha beta gamma delta epsilon varepsilon zeta eta theta iota kappa lambda mu nu xi rho "
    "sigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi "
    "Omega".split()
)
# What closes each bracket, the signs that multiply and divide, and where a written product ends.
CLOSES = {"(": ")", "[": "]", r"\{": r"\}", r"\lfloor": r"\rfloor", r"\lceil": r"\rceil"}
TIMES = frozenset({r"\times", r"\cdot", "*", "\u00d7", "\u00b7"})
DIVIDES = frozenset({r"\div", "/", "÷"})
OPENS = frozenset({"(", "[", "{"})
NO_FACTOR = frozenset({*CLOSES.values(), "}", "|", ",", "+", "-"})

# Each takes what follows it as its own.
BIG_OPERATORS = frozenset({r"\int", r"\sum", r"\prod", r"\lim"})


class Unreadable(SolveServiceError):
    """No one reading of the draft."""


# Typed or pasted as its own character; the tokens know the times, dot and division signs.
_GLYPHS = str.maketrans(
    {
        "\u2212": "-",
        "\u22c5": r"\cdot ",
        "\u2217": r"\cdot ",
        "\u2215": "/",
        "\u2044": "/",
        "\u03c0": r"\pi ",
        "\u221e": r"\infty ",
        "\u2264": r"\leq ",
        "\u2265": r"\geq ",
        "\u2260": r"\ne ",
    }
)


def as_keyed(draft: str) -> str:
    """A draft from the phone's own keyboard as the math keys write it: ``x²`` is ``x^2``."""
    return fold_subscript_runs(fold_superscript_runs(draft.translate(_GLYPHS)))


_SYMBOL = re.compile(
    r"\s+|\\(?:left|right|displaystyle|limits)(?![A-Za-z])|\\q?quad(?![A-Za-z])|\\[,;:! ]|[$~]"
    r"|(\\mathrm)(\{)([A-Za-z]+)(?=\})"
    r"|(\\[A-Za-z]+|\\[{}%]|\d+(?:\.\d*)?|\.\d+|[A-Za-z]+|.)",
    re.DOTALL,
)
# A word typed without its backslash: "ln(2)" is the logarithm, never l times n of 2.
_TYPED_NAMES = frozenset({*FUNCTION_NAMES, "pi"})
_HOLDS_A_NAME = re.compile(
    "|".join((*FUNCTION_NAMES, "pi", "sqrt", "cbrt", "abs", "mod", "rad", "deg", "lim", "int",
              "sum", "max", "min", "gcd", "lcm", "sgn", "floor", "ceil"))
)  # fmt: skip


# ``1e-3``: a thousandth to the chat, e - 3 on the keypad.
_SCIENTIFIC = re.compile(r"\d\.?[eE][-+\u2212]\d")


def symbols_of(latex: str) -> list[str]:
    """Letters side by side are factors, unless they spell a name: alone it is that function,
    and among others (``xsin``, ``asin``, ``sqrt``) no one reading of it is sure."""
    if _SCIENTIFIC.search(latex):
        raise Unreadable("a scientific number, or e less a number")
    symbols: list[str] = []
    # ``2 \\div 1/4`` divides by a quarter, as the chat and the phone read it.
    for found in _SYMBOL.finditer(group_divided_fractions(latex)):
        if found[1]:
            symbols += [found[1], found[2], *found[3]]
            continue
        symbol = found[4]
        if symbol is None:
            continue
        if len(symbol) == 1 or not symbol.isalpha():
            symbols.append(symbol)
        elif symbol in _TYPED_NAMES:
            symbols.append(f"\\{symbol}")
        elif _HOLDS_A_NAME.search(symbol):
            raise Unreadable(symbol)
        else:
            symbols += symbol
    return symbols


def in_bare_exponent(symbols: list[str], at: int) -> bool:
    """The symbol at ``at`` is a power's own, typed without braces: ``2^3``, ``2^-3``."""
    while at > 0 and symbols[at - 1] in ("+", "-"):
        at -= 1
    return at > 0 and symbols[at - 1] == "^"


def names_a_letter(symbols: list[str]) -> bool:
    return bool(symbols) and (symbols[0].isalpha() or symbols[0].removeprefix("\\") in GREEK)


def unboxed(symbols: list[str]) -> list[str]:
    """The symbols without the braces of a key's box: ``d{t}`` is ``dt``."""
    return [symbol for symbol in symbols if symbol not in ("{", "}")]


def order_of(tokens: list[str]) -> int:
    """The order ``^{2}`` states; 1 for none."""
    bare = unboxed(tokens)
    if not bare:
        return 1
    if len(bare) == 2 and bare[0] == "^" and bare[1] in ("2", "3", "4"):
        return int(bare[1])
    raise Unreadable("an order")
