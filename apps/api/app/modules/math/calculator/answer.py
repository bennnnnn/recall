"""What the calculator page shows under a draft: its value, its simpler form, its
solutions, or whether it is true."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import sympy as sp

from app.core.config import get_settings
from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.statement import statement
from app.modules.math.calculator.symbols import as_keyed, symbols_of
from app.modules.math.calculator.system import is_system, system
from app.modules.math.calculator.worked_out import (
    MAX_ANSWER_CHARS,
    CalculatorAnswer,
    decimal,
    same,
    worked_out,
)
from app.modules.math.solve.declines import sympy_decline
from app.services.solving import SolveServiceError
from app.services.stem.rounding_rule import number_latex

_RELATION = re.compile(r"[<>]\s*=|=|<|>|\\(?:leq?|geq?)(?![A-Za-z])")
# Relations of sets, congruences and the like, and a list of answers: no equation to solve.
_NO_EQUATION = re.compile(
    r"\\(?:neq?|approx|equiv|pm|mp|int|iint|iiint|oint|sum|prod|lim|partial|to|in|notin|subset|"
    r"subseteq|cup|cap|sim|cong|Rightarrow|Leftrightarrow|bmod|forall|exists)(?![A-Za-z])|,|:"
    # A derivative; the d of ``\\frac{d}{2}`` is a letter.
    r"|\\frac\{d[^{}]*(?:\^\{\d\})?\}\{d ?[A-Za-z\\]"
)


# Between two solutions on the page's one line.
_BETWEEN = r",\quad "
_UNDER_A_SUM = re.compile(r"\\(?:sum|prod)\s*_\s*\{")
_CLOSING_SPACE = re.compile(r"(?:\s|~|\\[,;:! ]|\\q?quad(?![A-Za-z]))+\Z")


def _for_the_chat(latex: str) -> str:
    """The draft as the calculator read it, symbol by symbol, for the chat's reader."""
    written = re.sub(r"(?<!\\)([{}^_]) | (?=[{}^_])", r"\1", " ".join(symbols_of(latex)))
    written = re.sub(r"(?<=\\mathrm\{)[A-Za-z ]+", lambda n: n[0].replace(" ", ""), written)
    # The chat's reader knows ``\\sqrt[3]{x}`` written tight.
    written = re.sub(r"\\sqrt \[ ([^\[\]]*) \]", r"\\sqrt[\1]", written)
    return re.sub(r"([<>]) =", r"\1=", written)


def calculate(draft: str) -> CalculatorAnswer | None:
    """The answer to a draft of the math keyboard, or None when the page shows nothing. Runs in
    the SymPy pool."""
    if is_system(draft):
        return _system(_without_closing_equals(draft))
    latex = _without_closing_equals(as_keyed(draft))
    if not latex:
        return None
    found: CalculatorAnswer | None = None
    with sympy_decline() as declined:
        found = statement(latex)
        if found is None:
            solves = _RELATION.search(_without_limits(latex))
            found = _solved(latex) if solves else worked_out(latex)
    if declined or found is None or len(found.latex) > MAX_ANSWER_CHARS:
        return None
    return found


def _without_closing_equals(draft: str) -> str:
    """The draft without the ``=`` that asks for its value, as a calculator's = key does."""
    latex = _CLOSING_SPACE.sub("", draft.replace("$", "").lstrip())
    return _CLOSING_SPACE.sub("", latex.removesuffix("=")).strip()


def _system(draft: str) -> CalculatorAnswer | None:
    with sympy_decline() as declined:
        found = system(draft)
    return None if declined or found is None or len(found.latex) > MAX_ANSWER_CHARS else found


def _without_limits(latex: str) -> str:
    """The draft without the ``n = 1`` under a ∑ or ∏, which is no equation."""
    kept, at = "", 0
    for found in _UNDER_A_SUM.finditer(latex):
        if found.start() < at:
            continue
        kept += latex[at : found.start()] + " "
        at, depth = found.end(), 1
        while depth and at < len(latex):
            depth += (latex[at] == "{") - (latex[at] == "}")
            at += 1
    return kept + latex[at:]


def _solved(latex: str) -> CalculatorAnswer | None:
    """The solutions the chat's solver finds, for a draft whose every symbol was read."""
    written = _for_the_chat(latex)
    if _NO_EQUATION.search(written):
        return None
    sides = [read_expression(side) for side in _RELATION.split(latex)]
    if not any(side.has_unknown for side in sides):
        return None  # nothing to solve
    if any(side.bare_degrees for side in sides):
        return None  # the solver would take the 30 of sin(30) for radians
    # Imported here: the chat's whole reader, needed for no other draft.
    from app.modules.math.tools.block import verified_block
    from app.modules.math.tools.prompt import read_math_request

    request = read_math_request(
        f"${written}$",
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
    if r"\text{no real solution}" in answer:
        return CalculatorAnswer("no_real_solution") if answer.startswith(r"\text") else None
    if r"\text{all real" in answer:
        return CalculatorAnswer("all_real")
    line = _one_line(answer)
    if re.search(r"\\text|W\\left", line):
        return None  # an English sentence on a page in eight languages, or Lambert's W
    return None if same(line, latex) else CalculatorAnswer("value", line)


def _one_line(answer: str) -> str:
    """Several solutions on one line, without words: the phone speaks eight languages."""
    rows = re.sub(r"\\(?:begin|end)\{aligned\}", "", answer).split(r"\\")
    line = _BETWEEN.join(row.replace("&", "").strip() for row in rows)
    solutions = re.split(r"\s*\\text\{ or \}\s*|,\\quad ", line)
    if len(solutions) == 2 and (both := _as_plus_minus(*solutions)):
        solutions = [both]
    shown = decimal if len(solutions) == 1 else number_latex
    line = _BETWEEN.join(_with_decimals(solution, shown) for solution in solutions)
    # Three long roots do not fit with their decimals: the roots alone, never an empty row.
    return line if len(line) <= MAX_ANSWER_CHARS else _BETWEEN.join(solutions)


def _as_plus_minus(first: str, second: str) -> str | None:
    """``x = \\frac{3 \\pm \\sqrt{5}}{2}`` for its two roots, as a book writes them."""
    if any(r"\pm" in each or r"\sqrt" not in each for each in (first, second)):
        return None
    if any(" = " not in each for each in (first, second)):
        return None  # the two ranges of an inequality
    roots = [
        read_expression(each.partition(" = ")[2], radians=True).value for each in (first, second)
    ]
    middle, away = sp.simplify(sum(roots) / 2), sp.simplify(sp.Abs(roots[1] - roots[0]) / 2)
    if not (middle.is_Rational and middle and (away**2).is_Rational):
        return None
    under = sp.ilcm(middle.q, sp.fraction(away)[1])
    both = rf"{middle * under} \pm {sp.latex(away * under)}"
    name = first.partition(" = ")[0]
    return f"{name} = {both}" if under == 1 else rf"{name} = \frac{{{both}}}{{{under}}}"


def _with_decimals(solution: str, shown: Callable[[Any], str]) -> str:
    """``x = \\sqrt{10} \\approx 3.16227766`` for a value with a root, a power or a logarithm."""
    _, equals, value = solution.partition(" = ")
    if not equals or not re.search(r"\\(?:sqrt|ln|log|pi)|\^", value):
        return solution
    both = [value.replace(r"\pm", sign, 1) for sign in "+-"] if r"\pm" in value else [value]
    values = [read_expression(each, radians=True).value for each in both]
    if any(each.free_symbols or not each.is_real for each in values):
        return solution
    if value.startswith(r"\pm"):
        return rf"{solution} \approx \pm {shown(values[0])}"
    if len(values) == 2:  # side by side, on a line that is one phone wide
        shown = number_latex
    return rf"{solution} \approx " + r",\; ".join(map(shown, values))
