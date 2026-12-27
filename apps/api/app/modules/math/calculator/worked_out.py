"""A calculation's value, or its simpler form: the calculator's part that solves no equation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

import sympy as sp
from sympy.functions.elementary.trigonometric import TrigonometricFunction

from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.symbols import as_keyed
from app.modules.math.solve.complex_form import a_plus_bi
from app.modules.math.solve.declines import sympy_decline
from app.services.solving import SolveServiceError

AnswerKind = Literal["value", "no_solution", "no_real_solution", "all_real"]

# A longer answer does not fit the page's one line.
MAX_ANSWER_CHARS = 160
_MAX_EXACT_CHARS = 48
_RAD = sp.Symbol(r"\mathrm{rad}", positive=True)
# A power of two past which a value is too large or too small to write.
_MAX_BINARY_EXPONENT = 100_000
_CALL = re.compile(r"\{\\left\(((?:(?!\\left\(|\\right\)).)*) \\right\)\}")
_ELEMENTARY = frozenset(
    {
        "sin", "cos", "tan", "cot", "sec", "csc", "asin", "acos", "atan", "acot", "asec", "acsc",
        "sinh", "cosh", "tanh", "coth", "sech", "csch", "asinh", "acosh", "atanh", "exp", "log",
        "Abs", "sign", "factorial", "floor", "ceiling", "binomial", "Mod",
    }
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class CalculatorAnswer:
    kind: AnswerKind
    # ``= x^{2} - 1``, ``x = 3``; "" for a kind the phone words itself.
    latex: str = ""


def exact_value(latex: str) -> str | None:
    """What a formula comes to, exactly: ``\\frac{7}{2}`` of ``= \\frac{7}{2} = 3.5``. None for
    one the page shows only rounded, or not at all."""
    found = None
    with sympy_decline() as declined:
        found = worked_out(as_keyed(latex))
    if declined or found is None or not found.latex.startswith("= "):
        return None
    value = re.split(r" = | \\approx ", found.latex.removeprefix("= "))[0]
    return value if len(value) <= MAX_ANSWER_CHARS else None


def worked_out(latex: str) -> CalculatorAnswer | None:
    reading = read_expression(latex)
    value = reading.value
    if reading.antiderivative:
        shown = _shortest(value)
        return CalculatorAnswer("value", f"= {_tex(shown)} + C") if _readable(shown) else None
    if value in (sp.oo, -sp.oo):
        return CalculatorAnswer("value", f"= {_tex(value)}")
    if value.is_number:
        text = _number(value)
        return CalculatorAnswer("value", text) if text else None
    for form in _forms(value):
        text = _tex(_in_decimals(form) if "." in latex else form)
        if _readable(form) and not same(text, latex):
            return CalculatorAnswer("value", f"= {text}")
    return None


def _forms(value: Any) -> list[Any]:
    """Simpler ways to write it, the first that is not what was typed being the answer: as it
    came to, simplified, multiplied out, factored."""
    simple = _shortest(value)
    forms = [simple, sp.expand(value)]
    if value.is_polynomial(*value.free_symbols):
        factored = sp.factor(value)
        if factored.is_Mul or factored.is_Pow:
            forms.append(factored)
    return forms


def _in_decimals(value: Any) -> Any:
    """``0.75 x`` for a draft that wrote decimals; a root's or a power's fraction stays one, and
    so does each where a decimal would round one (``x/3 + 0.5``)."""
    if any(not power.exp.is_Integer for power in value.atoms(sp.Pow)):
        return value
    parts = [n for n in value.atoms(sp.Rational) if not n.is_Integer]
    decimals = {n: sp.Float(str(sp.N(n, 10))) for n in parts}
    if any(sp.Rational(str(decimal)) != n for n, decimal in decimals.items()):
        return value
    return value.xreplace(decimals)


def _shortest(value: Any) -> Any:
    return min((sp.expand(value), sp.simplify(value), value), key=sp.count_ops)


def _readable(value: Any) -> bool:
    if value.has(sp.nan, sp.zoo, sp.Piecewise):
        return False
    return all(type(call).__name__ in _ELEMENTARY for call in value.atoms(sp.Function))


def _number(value: Any) -> str | None:
    """``= 4``, ``= \\frac{7}{3} \\approx 2.333333333``, ``\\approx 1.7``, ``= 2 + 3 i``."""
    if value.has(sp.nan, sp.zoo, sp.oo) or not _readable(value):
        return None
    exact = sp.simplify(value)
    if exact.is_real is False or exact.has(sp.I):
        real, imaginary = exact.as_real_imag()
        if imaginary != 0:
            pair = _plain_calls(a_plus_bi(_in_radians(exact)) or "")
            return f"= {pair or _tex(exact)}" if max(len(pair or ""), 0) <= 80 else None
        exact = real
    if exact.is_Integer:
        text = str(exact)
        return f"= {text}" if len(text) <= 30 else rf"\approx {_decimal(exact)}"
    text = _tex(exact)
    about = _decimal(exact)
    if exact.is_Rational and sp.Rational(about if _plain(about) else 0) == exact:
        return f"= {text} = {about}"
    return rf"= {text} \approx {about}" if len(text) <= _MAX_EXACT_CHARS else rf"\approx {about}"


def _plain(text: str) -> bool:
    return re.fullmatch(r"-?\d+(?:\.\d+)?", text) is not None


def _decimal(value: Any) -> str:
    """Ten significant figures, as the phone's own values have, past a float's range too."""
    number = sp.N(value, 20)
    if not number:
        return "0"
    _, _, exponent, bits = number._mpf_
    if abs(exponent + bits) > _MAX_BINARY_EXPONENT:
        raise SolveServiceError("too large or too small to write")
    mantissa, power = f"{Decimal(str(number)):.9e}".split("e")
    if -4 <= int(power) < 10:
        return f"{float(number):.10g}"
    return rf"{mantissa.rstrip('0').rstrip('.')} \times 10^{{{int(power)}}}"


def _in_radians(value: Any) -> Any:
    """An angle left as a plain number says its unit: the page reads a bare ``sin(30)`` as 30°."""
    return value.xreplace(
        {
            call: call.func(call.args[0] * _RAD, evaluate=False)
            for call in value.atoms(TrigonometricFunction)
            if call.args[0].is_number and not (call.args[0] / sp.pi).is_rational
        }
    )


def _tex(value: Any) -> str:
    value = _in_radians(value)
    return _plain_calls(str(sp.latex(value, ln_notation=True, inv_trig_style="power")))


def _plain_calls(text: str) -> str:
    # ``\sin{\left(x \right)}`` as the page writes it, ``\sin(x)``, from the innermost call out.
    while (plain := _CALL.sub(r"(\1)", text)) != text:
        text = plain
    return text


def same(answer: str, draft: str) -> bool:
    """The answer only says the draft again: the same symbols, in whatever order."""
    return _symbols(answer) == _symbols(draft)


def _symbols(latex: str) -> list[str]:
    bare = re.sub(
        r"\\(?:left|right|times|cdot|mathrm|displaystyle)(?![A-Za-z])|\\[,;:! ]", " ", latex
    )
    return sorted(re.findall(r"\\[A-Za-z]+|\d+(?:\.\d+)?|[^\s{}()]", bare))
