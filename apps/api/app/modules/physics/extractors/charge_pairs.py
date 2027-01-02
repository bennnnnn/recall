"""Charge multiplicity shared by electrostatic calculations and field diagrams."""

from __future__ import annotations

import re

from app.modules.physics.extractors.circuit_patterns import _COULOMB_PATTERN
from app.modules.physics.extractors.stated_values import ordered_values
from app.modules.physics.extractors.unit_patterns import NUMBER
from app.services.text.number_text import fold_scientific

_PAIR = r"\b(?:two|2)\s+(?:(?:positive|negative)\s+)?(?:point\s+)?charges\b"
_TWO_CHARGES_RE = re.compile(_PAIR, re.I)
_AMOUNT = rf"\+?{NUMBER}\s*(?:{_COULOMB_PATTERN})\b"
# A shared amount must belong to the pair. "Each" in a later question
# about the force on each charge does not supply a missing second charge.
_EACH_AMOUNT = (
    r"each\s+(?:(?:of|with|having|carry|carries|carrying|have|has|are|is)\s+)?"
    rf"(?:(?:an?\s+)?(?:charge|magnitude)\s+(?:of\s+)?)?{_AMOUNT}"
)
# "two charges have a charge of 2 nC each", "two charges of equal magnitude 2 nC each".
_SAID_OF_BOTH = (
    r"(?:of|have|carry|with)\s+(?:(?:an?|equal)\s+)?(?:(?:charge|magnitude)s?\s+)?(?:of\s+)?"
)
_TWO_EQUAL_CHARGES_RE = re.compile(
    rf"{_PAIR}(?:\s+{_SAID_OF_BOTH}{_AMOUNT}\s+each\b|[^?]{{0,80}}?\b{_EACH_AMOUNT})"
    rf"|\b(?:two|2)\s+(?:(?:identical|equal|like|similar|positive|negative)\s+){{0,2}}"
    rf"{_AMOUNT}\s+(?:point\s+)?charges\b"
    r"|\b(?:two|2)\s+(?:identical|equal)\s+(?:point\s+)?charges\b",
    re.I,
)


def shared_charge_pair(text: str) -> bool:
    """Whether one stated amount describes both charges in the solve and the field."""
    return _TWO_EQUAL_CHARGES_RE.search(fold_scientific(text)) is not None


CHARGE_PAIR_CUES: tuple[re.Pattern[str], ...] = (_TWO_CHARGES_RE, _TWO_EQUAL_CHARGES_RE)


def charge_values(text: str) -> list[tuple[float, str]]:
    """One measurement per stated charge, including explicitly equal pairs."""
    charges = ordered_values(text, _COULOMB_PATTERN)
    return charges * 2 if len(charges) == 1 and shared_charge_pair(text) else charges
