"""What the calculator page shows under a draft: its value, its simpler form, or its solutions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

import sympy as sp

from app.core.config import get_settings
from app.modules.math.calculator.reader import read_expression
from app.modules.math.solve.complex_form import a_plus_bi
from app.modules.math.solve.declines import sympy_decline
from app.services.solving import SolveServiceError

AnswerKind = Literal["value", "no_solution", "all_real"]

# A longer answer does not fit the page's one line.
_MAX_ANSWER_CHARS = 160
_MAX_EXACT_CHARS = 48
_RELATION = re.compile(r"=|<|>|\\(?:leq?|geq?)(?![A-Za-z])")
# Relations of sets, congruences and the like, and a list of answers: no equation to solve.
_NO_EQUATION = re.compile(
    r"\\(?:neq?|approx|equiv|pm|mp|int|iint|iiint|oint|sum|prod|lim|partial|to|in|notin|subset|"
    r"subseteq|cup|cap|sim|cong|Rightarrow|Leftrightarrow|bmod|forall|exists)(?![A-Za-z])|,|:|\\frac\{d"
)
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


def calculate(draft: str) -> CalculatorAnswer | None:
    """The answer to a draft of the math keyboard, or None when the page shows nothing. Runs in
    the SymPy pool."""
    latex = draft.replace("$", "").strip().removesuffix("=").strip()
    if not latex:
        return None
    found: CalculatorAnswer | None = None
    with sympy_decline() as declined:
        found = _solved(latex) if _RELATION.search(_without_limits(latex)) else _worked_out(latex)
    if declined or found is None or len(found.latex) > _MAX_ANSWER_CHARS:
        return None
    return found


def exact_value(draft: str) -> str | None:
    """The draft's answer alone, exactly: ``\\frac{7}{2}`` of ``= \\frac{7}{2} = 3.5``. None for
    one the page shows only rounded."""
    found = calculate(draft)
    if found is None or not found.latex.startswith("= "):
        return None
    return re.split(r" = | \\approx ", found.latex.removeprefix("= "))[0]


def _without_limits(latex: str) -> str:
    """The draft without the ``n = 1`` under a ∑ or ∏, which is no equation."""
    return re.sub(r"\\(?:sum|prod)_\{[^{}]*\}", " ", latex)


# A calculation.


def _worked_out(latex: str) -> CalculatorAnswer | None:
    value, antiderivative = read_expression(latex)
    if antiderivative:
        shown = _shortest(value)
        return CalculatorAnswer("value", f"= {_tex(shown)} + C") if _readable(shown) else None
    if value in (sp.oo, -sp.oo):
        return CalculatorAnswer("value", f"= {_tex(value)}")
    if value.is_number:
        text = _number(value)
        return CalculatorAnswer("value", text) if text else None
    for form in _forms(value):
        text = _tex(_in_decimals(form) if "." in latex else form)
        if _readable(form) and not _same(text, latex):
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
    """``0.75 x`` for a draft that wrote decimals; a root's or a power's fraction stays one."""
    if any(not power.exp.is_Integer for power in value.atoms(sp.Pow)):
        return value
    parts = [n for n in value.atoms(sp.Rational) if not n.is_Integer]
    return value.xreplace({n: sp.Float(str(sp.N(n, 10))) for n in parts})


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
            pair = a_plus_bi(exact)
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
    """Ten significant figures, as the phone's own values have."""
    number = float(sp.N(value, 20))
    text = f"{number:.10g}"
    if "e" not in text:
        return text
    mantissa, exponent = text.split("e")
    return rf"{mantissa} \times 10^{{{int(exponent)}}}"


def _tex(value: Any) -> str:
    text = str(sp.latex(value, ln_notation=True, inv_trig_style="power"))
    # ``\sin{\left(x \right)}`` as the page writes it, ``\sin(x)``, from the innermost call out.
    while (plain := _CALL.sub(r"(\1)", text)) != text:
        text = plain
    return text


def _same(answer: str, draft: str) -> bool:
    """The answer only says the draft again: the same symbols, in whatever order."""
    return _symbols(answer) == _symbols(draft)


def _symbols(latex: str) -> list[str]:
    bare = re.sub(
        r"\\(?:left|right|times|cdot|mathrm|displaystyle)(?![A-Za-z])|\\[,;:! ]", " ", latex
    )
    return sorted(re.findall(r"\\[A-Za-z]+|\d+(?:\.\d+)?|[^\s{}()]", bare))


# An equation or an inequality.


def _solved(latex: str) -> CalculatorAnswer | None:
    """The solutions the chat's solver finds, for a draft whose every symbol was read."""
    if _NO_EQUATION.search(latex):
        return None
    sides = [read_expression(side)[0] for side in _RELATION.split(latex)]
    if not any(side.free_symbols for side in sides):
        return None  # 2 + 2 = 5: nothing to solve
    # Imported here: the chat's whole reader, needed for no other draft.
    from app.modules.math.tools.block import verified_block
    from app.modules.math.tools.prompt import read_math_request

    request = read_math_request(
        f"${latex}$",
        has_image_attachment=False,
        image_math_extract=None,
        needs_math=None,
        prior_user_messages=None,
    )
    if request.intent is None or request.intent.kind not in ("equation", "inequality"):
        return None
    block = verified_block(request.intent, get_settings())
    answer = block.canonical_answer if block is not None else None
    if not answer:
        raise SolveServiceError("no solution found")
    if r"\text{no solution}" in answer:
        return CalculatorAnswer("no_solution") if answer.startswith(r"\text") else None
    if r"\text{all real numbers}" in answer:
        return CalculatorAnswer("all_real")
    line = _one_line(answer)
    return None if _same(line, latex) else CalculatorAnswer("value", line)


def _one_line(answer: str) -> str:
    """Several solutions on one line, without words: the phone speaks eight languages."""
    rows = re.sub(r"\\(?:begin|end)\{aligned\}", "", answer).split(r"\\")
    line = r",\quad ".join(row.replace("&", "").strip() for row in rows)
    return re.sub(r"\s*\\text\{ or \}\s*", r",\\quad ", line)
