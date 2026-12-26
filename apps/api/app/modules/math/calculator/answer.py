"""What the calculator page shows under a draft: its value, its simpler form, or its solutions."""

from __future__ import annotations

import re

from app.core.config import get_settings
from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.symbols import in_bare_exponent, symbols_of
from app.modules.math.calculator.worked_out import (
    MAX_ANSWER_CHARS,
    CalculatorAnswer,
    same,
    worked_out,
)
from app.modules.math.solve.declines import sympy_decline
from app.services.solving import SolveServiceError

_RELATION = re.compile(r"[<>]\s*=|=|<|>|\\(?:leq?|geq?)(?![A-Za-z])")
# Relations of sets, congruences and the like, and a list of answers: no equation to solve.
_NO_EQUATION = re.compile(
    r"\\(?:neq?|approx|equiv|pm|mp|int|iint|iiint|oint|sum|prod|lim|partial|to|in|notin|subset|"
    r"subseteq|cup|cap|sim|cong|Rightarrow|Leftrightarrow|bmod|forall|exists)(?![A-Za-z])|,|:"
    # A derivative; the d of ``\\frac{d}{2}`` is a letter.
    r"|\\frac\{d[^{}]*(?:\^\{\d\})?\}\{d ?[A-Za-z\\]"
)


# ``7\\frac{1}{3}``, symbol by symbol.
_MIXED = re.compile(r"(\d+) \\frac \{ (\d+) \} \{ (\d+) \}")
_UNDER_A_SUM = re.compile(r"\\(?:sum|prod)\s*_\s*\{")
_CLOSING_SPACE = re.compile(r"(?:\s|~|\\[,;:! ]|\\q?quad(?![A-Za-z]))+\Z")


def _for_the_chat(latex: str) -> str:
    """The draft as the calculator read it, symbol by symbol, for the chat's reader. That one
    takes ``7\\frac{1}{3}x`` for 7 times a third of x: it is given 22/3."""
    symbols = symbols_of(latex)
    improper: list[str] = []
    at = 0
    while at < len(symbols):
        mixed = _MIXED.fullmatch(" ".join(symbols[at : at + 8]))
        if mixed and not in_bare_exponent(symbols, at):
            whole, top, bottom = (int(part) for part in mixed.groups())
            improper += [r"\frac", "{", str(whole * bottom + top), "}", "{", str(bottom), "}"]
            at += 8
        else:
            improper.append(symbols[at])
            at += 1
    written = re.sub(r"(?<!\\)([{}^_]) | (?=[{}^_])", r"\1", " ".join(improper))
    written = re.sub(r"(?<=\\mathrm\{)[A-Za-z ]+", lambda n: n[0].replace(" ", ""), written)
    return re.sub(r"([<>]) =", r"\1=", written)


def calculate(draft: str) -> CalculatorAnswer | None:
    """The answer to a draft of the math keyboard, or None when the page shows nothing. Runs in
    the SymPy pool."""
    latex = _CLOSING_SPACE.sub("", draft.replace("$", "").strip())
    latex = _CLOSING_SPACE.sub("", latex.removesuffix("=")).strip()
    if not latex:
        return None
    found: CalculatorAnswer | None = None
    with sympy_decline() as declined:
        found = _solved(latex) if _RELATION.search(_without_limits(latex)) else worked_out(latex)
    if declined or found is None or len(found.latex) > MAX_ANSWER_CHARS:
        return None
    return found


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
        return None  # 2 + 2 = 5: nothing to solve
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
    if r"\text{all real numbers}" in answer:
        return CalculatorAnswer("all_real")
    line = _one_line(answer)
    if r"\text" in line:
        return None  # an English sentence, on a page in eight languages
    return None if same(line, latex) else CalculatorAnswer("value", line)


def _one_line(answer: str) -> str:
    """Several solutions on one line, without words: the phone speaks eight languages."""
    rows = re.sub(r"\\(?:begin|end)\{aligned\}", "", answer).split(r"\\")
    line = r",\quad ".join(row.replace("&", "").strip() for row in rows)
    return re.sub(r"\s*\\text\{ or \}\s*", r",\\quad ", line)
