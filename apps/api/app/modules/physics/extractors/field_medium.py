"""Shared applicability of free-space field laws."""

import re

from app.modules.physics.givens import unit_expression

MATERIAL_MARKER = "nonvacuumfield"
# The charge stated first is not the one the field is asked of: it was shared or led away.
MOVED_CHARGE_MARKER = "movedcharge"

_VACUUM = r"(?:vacuum|free[\s-]+space)"
_FREE_SPACE_CONSTANT = re.compile(
    rf"\b(?:{_VACUUM}\s+permittivity|permittivity\s+of\s+(?:a\s+)?{_VACUUM})\b", re.I
)
# An environment can be named without giving its permittivity. Keep output
# units, layout and field descriptions separate from the surrounding substance.
_ENVIRONMENT = re.compile(
    r"\b(?:in|within|inside|through)\s+(?:(?:a|an|the)\s+)?"
    r"(?=[a-z])",
    re.I,
)
_FREE_OR_DESCRIPTION = re.compile(
    rf"(?:{_VACUUM}|air|si|terms|scientific|which|each|total|order|equilibrium|magnitude|"
    r"(?:(?:same|opposite|horizontal|vertical|straight|single|common|[xyz]|[xyz]-?[xyz]|uniform|"
    r"electric|positive|negative|[-+])\s+){0,2}"
    r"(?:diagram|figure|picture|space|line|row|plane|direction|position|axis|field|triangle|square|lab|laboratory))"
    r"\b",
    re.I,
)
_UNIT_WORD = re.compile(r"[a-zµμ]+", re.I)

# The available point-charge laws use free-space permittivity. A material
# or a supplied permittivity changes the law for force, energy and field alike.
_MATERIAL = re.compile(
    r"\b(?:dielectrics?|permittivit\w*|medium|kappa|immersed|submerged)\b"
    r"|κ|[εϵ](?!\s*_?\s*\{?[0₀])|\b(?:epsilon|eps)_?\s*r\b",
    re.I,
)


# A redistribution requires a separate solve before its final charges can be used as givens.
_REDISTRIBUTION = re.compile(
    r"\b(?:touch(?:es|ed|ing)?|contact|ground(?:ed|ing)?|earthed|redistribut\w*|discharg\w*|"
    r"transfer(?:s|red|ring)?|connect\w*\s+(?:by|with|via)\s+(?:a\s+)?(?:conducting\s+)?wire)\b",
    re.I,
)


def charge_moved(text: str) -> bool:
    """A stated charge is shared, transferred or led to earth before the question's state."""
    return _REDISTRIBUTION.search(text) is not None


def _names_a_unit(text: str, at: int) -> bool:
    """ "in millinewtons", "in N": the unit an answer is asked in."""
    word = _UNIT_WORD.match(text, at)
    if word is None:
        return False
    # The catalog's rules read lowercase text: "in n/c" is still N/C.
    return unit_expression(word[0]) is not None or unit_expression(word[0].upper()) is not None


def material_field(text: str) -> bool:
    """An insulating body alone need not change the medium between charges."""
    if _MATERIAL.search(_FREE_SPACE_CONSTANT.sub("", text)):
        return True
    return any(
        not _FREE_OR_DESCRIPTION.match(text, match.end()) and not _names_a_unit(text, match.end())
        for match in _ENVIRONMENT.finditer(text)
    )
