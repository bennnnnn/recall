"""Shared applicability of free-space field laws."""

import re

MATERIAL_MARKER = "nonvacuumfield"

# The available point-charge laws use free-space permittivity. A material
# or a supplied permittivity changes the law for force, energy and field alike.
_MATERIAL = re.compile(
    r"\b(?:dielectrics?|permittivit\w*|medium|kappa|immersed|submerged)\b"
    r"|κ|[εϵ](?!\s*_?\s*\{?[0₀])|\b(?:epsilon|eps)_?\s*r\b",
    re.I,
)


def material_field(text: str) -> bool:
    """An insulating body alone need not change the medium between charges."""
    return _MATERIAL.search(text) is not None
