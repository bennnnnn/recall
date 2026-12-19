"""Whether a question asks for one element inside the compound it names.

"How many grams of sodium are in 2.5 mol of Na2SO4?" and "how many hydrogen atoms are in
9.0 g of water?" ask about the sodium and the hydrogen, not the compound. A reading that
answers for the whole compound (its mass, moles or particles) is no answer to them
(chemistry round, 2026-12-18: 360 g of Na2SO4 checked for 114.9 g of sodium).
"""

from __future__ import annotations

import re

from app.modules.chemistry.elements import BY_NAME as ELEMENT_NAMES
from app.modules.chemistry.elements import BY_SYMBOL
from app.modules.chemistry.formula import parse_formula

# The element after "grams of", with any charge it is written with ("Na+", "Cl⁻").
_PART = r"(?P<part>[A-Za-z]{1,12})(?:\^?\d?[+\-\u2212\u207a\u207b])?"
_ASKED_PART = re.compile(
    r"\b(?:grams?|g|kilograms?|kg|mass|moles?|mol|number|atoms?|ions?)\s+of\s+"
    rf"{_PART}(?:\s+(?:atoms?|ions?))?\s+"
    r"(?:(?:are\s+|is\s+|will\s+be\s+|would\s+be\s+)?(?:there\s+)?"
    r"(?:in|inside|contained\s+in|present\s+in)\b"
    # "How many grams of sodium does 2.5 mol of Na2SO4 contain?"
    r"|(?:does|do|did|will|would|can)\b(?:[^.?!\n]|\.(?=\d)){0,60}?\bcontain)"
    r"|\b(?P<counted>[A-Za-z]{1,12})\s+(?:atoms?|ions?)\s+(?:are\s+)?(?:there\s+)?(?:in|inside)\b",
    re.IGNORECASE,
)


# The operations that answer for the compound's own amount: its mass, moles or particles.
WHOLE_AMOUNT_OPS = frozenset(
    {
        "moles_to_mass",
        "mass_to_moles",
        "moles_to_particles",
        "mass_to_particles",
        "particles_to_moles",
        "particles_to_mass",
    }
)


def asks_an_element_inside(text: str, formula: str | None) -> bool:
    """Whether ``text`` asks for one element of the compound ``formula``: an element named,
    by name or symbol, as what is weighed or counted in it, that is not all of it."""
    if not formula:
        return False
    try:
        atoms = parse_formula(formula)
    except ValueError:
        return False
    if len(atoms) < 2:
        return False
    for match in _ASKED_PART.finditer(text):
        word = match.group("part") or match.group("counted")
        symbol = word if word in BY_SYMBOL else ELEMENT_NAMES.get(word.lower())
        if symbol is not None and symbol in atoms:
            return True
    return False
