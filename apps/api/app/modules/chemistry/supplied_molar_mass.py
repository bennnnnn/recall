"""A final instruction can supply the molar mass for a single substance conversion."""

from __future__ import annotations

import math
import re
from collections.abc import Callable

from app.modules.chemistry.schemas import ChemistryIntent
from app.modules.chemistry.species_words import substance_mentions
from app.services.text.number_text import SIGNED_DECIMAL_SCI

# M can also be a concentration. Only g/mol establishes which quantity it is.
_CUE = re.compile(
    r"\bmolar\s+mass\b|\b(?-i:M)\s*=|g\s*(?:/\s*mol(?:e)?s?\b|mol\s*\^?-1\b)",
    re.IGNORECASE,
)
_TRAILING = re.compile(
    r"(?<!\w)(?P<paren>\(\s*)?(?:(?:use|using)\s+)?"
    r"(?:(?:a\s+|the\s+)?molar\s+mass(?:\s*(?:of|=|is))?|(?-i:M)\s*=)\s*"
    rf"(?P<mass>{SIGNED_DECIMAL_SCI})\s*(?-i:g)\s*/\s*mol(?(paren)\s*\))"
    r"[.?!]?\s*\Z",
    re.IGNORECASE,
)
_CONVERSIONS = {"mass_to_moles", "moles_to_mass"}


def read_conversion(
    text: str, read: Callable[[str], ChemistryIntent | None]
) -> ChemistryIntent | None:
    """Read the ordinary question separately so the binder can also recognize a name."""
    if not _CUE.search(text):
        return read(text)
    match = _TRAILING.search(text)
    if match:
        question = text[: match.start()].rstrip(" ,;")
        base = read(question)
        if base and base.chemistry_op in _CONVERSIONS:
            mentions = substance_mentions(question)
            value = float(match["mass"])
            if (
                _CUE.search(question)
                or not mentions
                or len(mentions) != 1
                or mentions[0].formula != base.formula
                or question[mentions[0].end :].strip(" .?!")
                or not math.isfinite(value)
                or value <= 0
            ):
                return None
            return base.model_copy(
                update={
                    "params": {**base.params, "molar_mass": value},
                    "units": {**base.units, "molar_mass": "g/mol"},
                }
            )
    # Other laws read their own givens. A conversion must never silently substitute
    # a table value for an instruction that was incomplete or ambiguous.
    original = read(text)
    return None if original and original.chemistry_op in _CONVERSIONS else original
