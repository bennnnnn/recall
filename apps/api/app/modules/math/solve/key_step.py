"""One step of a verified trace, and the pieces every trace writes: an equation, its roots.

Below the traces (``key_steps``, ``key_steps_special``, ``log_key_steps``) and the
real-domain check (``real_domain``), so a module that writes steps need not import the
dispatcher that calls it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sympy import latex

from app.modules.math.solve.root_latex import compact_root_answer_lines


@dataclass(frozen=True)
class KeyStep:
    """One justified transformation. Formula is LaTeX without ``$`` wrappers."""

    label: str
    formula: str
    reason: str | None = None
    conditions: str | None = None
    branch: str | None = None


def canonical_root_formula(var: Any, solutions: list[Any]) -> str:
    lines = compact_root_answer_lines(str(var), solutions)
    return lines[0] if len(lines) == 1 else r" \text{ or } ".join(lines)


def equation_tex(left: Any, right: Any) -> str:
    return f"{latex(left)} = {latex(right)}"


_PLAIN_LABEL_TEX = re.compile(r"^[\w .,-]*$")


def label_tex(value: Any) -> str:
    """A value inside a step label: ``3`` stays plain, ``\\frac{3}{2}`` gets ``$``.

    Labels render as bold text, so LaTeX markup needs math delimiters to show
    as math; plain numbers and terms read the same either way.
    """
    tex = str(latex(value))
    # A number stays plain ("by 2"); a term is math ("$2 x$"), so it is set in
    # the same italic as the line it acts on.
    if _PLAIN_LABEL_TEX.match(tex) and not re.search(r"[A-Za-z]", tex):
        return tex
    return f"${tex}$"


# The dispatcher's own working of the equation a special trace reaches (``key_steps
# .worked_steps``), passed in so the traces stay below the dispatcher that calls them.
Worked = Callable[..., list[KeyStep]]
