"""Chemistry's readers in the subject order (``services/subjects/order``).

The order asks chemistry three things of a line besides whether it is a chemistry question:
whether a chemistry reader closes it, whether it is shaped like chemistry even when none
does, and whether it carries a chemistry symbol or amount at all. They are reached through
the adapter's file (``chemistry.subject``), so a cue added here reaches the order.
"""

from __future__ import annotations

import re

# What makes a chemistry question chemistry's even when no chemistry reader closes it: a
# symbol whose case is its meaning (pH, Ka), an amount in a chemistry unit (0.10 M, 3.0 mol,
# 98 g/mol), or a compound's formula (CH3COOH, NaCl). Maths read "Ka = 1.8 x 10^-5" as an
# equation in an unknown x and "verified" x = 55555.6; the question is chemistry's even when
# chemistry can only leave it to the model. This symbol set is the order's own: it differs
# from the question cue's (``request._SYMBOL_CUE``: Kw here, Rf, ΔG/H/S and E° there), and
# making them one is a behaviour change of its own.
ORDER_SYMBOL = re.compile(r"(?<![A-Za-z0-9])(?:pH|pOH|pKa|pKb|Ka|Kb|Kw|Ksp|Kc|Kp|Qc)(?![A-Za-z])")
ORDER_AMOUNT = re.compile(
    r"(?<![A-Za-z])(?:\d(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?\s*"
    r"(?:M|mM|mol(?:es?)?|mmol|mol/L|g/mol|mol/kg)(?![A-Za-z])"
)


def closed_calculation(text: str) -> bool:
    """A chemistry cue plus a complete extraction, before algebra can claim it."""
    from app.modules.chemistry.extract import extract_chemistry_intent
    from app.modules.chemistry.request import is_chemistry_question

    if not is_chemistry_question(text):
        return False
    return extract_chemistry_intent(text) is not None


def chemistry_shaped(text: str) -> bool:
    """A chemistry question by its symbols, amounts or formulas, solved or not."""
    from app.modules.chemistry.input_text import read_chemistry_text
    from app.modules.chemistry.request import is_chemistry_question, names_compound

    if not is_chemistry_question(text):
        return False
    read = read_chemistry_text(text)
    if ORDER_SYMBOL.search(read) or ORDER_AMOUNT.search(read):
        return True
    if names_compound(read):
        return True
    return _chemical_equation(read)


def chemistry_marked(text: str) -> bool:
    """A chemistry symbol or amount in the line, read with no chemistry reader (``pH``, ``Ka``,
    ``0.10 M``)."""
    return bool(ORDER_SYMBOL.search(text) or ORDER_AMOUNT.search(text))


def _chemical_equation(text: str) -> bool:
    """A reaction of real species ("2H2 + O2 -> 2H2O"), never a mapping such as "A -> B"."""
    from app.modules.chemistry.formula_patterns import EQUATION_RE
    from app.modules.chemistry.species import parse_reaction

    return any(parse_reaction(match.group(1)) is not None for match in EQUATION_RE.finditer(text))
