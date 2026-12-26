"""What the calculator page shows under a draft: its value, its simpler form, or its solutions."""

from __future__ import annotations

import re

from app.core.config import get_settings
from app.modules.math.calculator.reader import read_expression
from app.modules.math.calculator.worked_out import (
    MAX_ANSWER_CHARS,
    CalculatorAnswer,
    same,
    worked_out,
)
from app.modules.math.solve.declines import sympy_decline
from app.services.solving import SolveServiceError

_RELATION = re.compile(r"=|<|>|\\(?:leq?|geq?)(?![A-Za-z])")
# Relations of sets, congruences and the like, and a list of answers: no equation to solve.
_NO_EQUATION = re.compile(
    r"\\(?:neq?|approx|equiv|pm|mp|int|iint|iiint|oint|sum|prod|lim|partial|to|in|notin|subset|"
    r"subseteq|cup|cap|sim|cong|Rightarrow|Leftrightarrow|bmod|forall|exists)(?![A-Za-z])|,|:|\\frac\{d"
)


def calculate(draft: str) -> CalculatorAnswer | None:
    """The answer to a draft of the math keyboard, or None when the page shows nothing. Runs in
    the SymPy pool."""
    latex = draft.replace("$", "").strip().removesuffix("=").strip()
    if not latex:
        return None
    found: CalculatorAnswer | None = None
    with sympy_decline() as declined:
        found = _solved(latex) if _RELATION.search(_without_limits(latex)) else worked_out(latex)
    if declined or found is None or len(found.latex) > MAX_ANSWER_CHARS:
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
    return None if same(line, latex) else CalculatorAnswer("value", line)


def _one_line(answer: str) -> str:
    """Several solutions on one line, without words: the phone speaks eight languages."""
    rows = re.sub(r"\\(?:begin|end)\{aligned\}", "", answer).split(r"\\")
    line = r",\quad ".join(row.replace("&", "").strip() for row in rows)
    return re.sub(r"\s*\\text\{ or \}\s*", r",\\quad ", line)
