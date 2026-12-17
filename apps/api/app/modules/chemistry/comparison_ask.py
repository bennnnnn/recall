"""A question that asks how two values compare: a factor, a ratio, how many times, -fold.

"A solution changes from pH 5 to pH 3. By what factor does its [H+] change?" asks [H+] at
pH 3 over [H+] at pH 5. An operation that finds one value ([H+] = 1.0e-5 mol/L) answers
a different question, however right its number: only an operation whose answer is itself a
ratio (Graham's law, catalog ``RATIO_ANSWERS``) may answer a comparison; any other declines
and the model answers it (QA, 2026-12-17).
"""

from __future__ import annotations

import re

from app.modules.chemistry.catalog import RATIO_ANSWERS
from app.modules.chemistry.schemas import ChemistryIntent
from app.services.law_binding.ask import ask_clauses

# Asks that name a comparison themselves, wherever they stand in the sentence: "by what
# factor", "by how many times", "how many times larger", "how many-fold". A fold stated ("a
# 10-fold dilution") is a given, so only an asked one counts.
_COMPARISON = re.compile(
    r"\bby\s+(?:what|which|how\s+(?:much\s+of\s+a|big\s+a|large\s+a))\s+factor\b"
    r"|\bwhat\s+(?:is\s+)?(?:the\s+)?factor\s+(?:by\s+which|of\s+(?:increase|decrease|change))\b"
    r"|\bhow\s+many\s+times\b"
    r"|\b(?:how\s+many|what)[- ]?fold\b",
    re.IGNORECASE,
)
# The asked noun is a ratio of two things: "what is the ratio of [H+] in A to B", "find the
# rate ratio between He and Ne". A ratio named as a quantity ("the Rf ratio if the spot
# travels 3.0 cm", "the mass-to-charge ratio") is one value (review of #3109). "Using the
# mole ratio, how many moles…" uses one and asks moles: the ratio stands before the ask,
# outside its clause.
_ASKED_RATIO = re.compile(
    r"^\s*(?:is\s+|are\s+)?(?:the\s+)?(?:[\w-]+\s+){0,3}?ratios?\s+(?:of|between)\b", re.I
)


def asks_a_comparison(text: str) -> bool:
    """Whether ``text`` asks how two values compare rather than for one value."""
    if _COMPARISON.search(text):
        return True
    return any(_ASKED_RATIO.match(clause) for _, clause in ask_clauses(text))


def answers_the_comparison(text: str, intent: ChemistryIntent) -> bool:
    """False when ``text`` asks a comparison that ``intent``'s single value does not answer."""
    return intent.chemistry_op in RATIO_ANSWERS or not asks_a_comparison(text)
