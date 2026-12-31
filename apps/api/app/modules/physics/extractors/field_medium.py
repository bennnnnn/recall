"""Shared applicability of free-space field laws."""

import re

MATERIAL_MARKER = "nonvacuumfield"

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
    rf"(?:{_VACUUM}|air|newtons?|n|volts?|v|joules?|j|si|terms|scientific|"
    r"diagram|figure|line|row|straight\s+line|(?:uniform\s+)?electric\s+field)\b",
    re.I,
)

# The available point-charge laws use free-space permittivity. A material
# or a supplied permittivity changes the law for force, energy and field alike.
_MATERIAL = re.compile(
    r"\b(?:dielectrics?|permittivit\w*|medium|kappa|immersed|submerged)\b"
    r"|κ|[εϵ](?!\s*_?\s*\{?[0₀])|\b(?:epsilon|eps)_?\s*r\b",
    re.I,
)


def material_field(text: str) -> bool:
    """An insulating body alone need not change the medium between charges."""
    if _MATERIAL.search(_FREE_SPACE_CONSTANT.sub("", text)):
        return True
    return any(
        not _FREE_OR_DESCRIPTION.match(text, match.end()) for match in _ENVIRONMENT.finditer(text)
    )
