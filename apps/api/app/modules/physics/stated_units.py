"""Whether the unit written after a stated value is a constant's own kind.

"R = 8.3 Ω" is a resistance and "k = 9.0e9 N/m" a spring's stiffness, never the gas
constant or Coulomb's: a value is a constant's only with no unit after it or one of the
constant's own dimension (review of #2896). Pure: text in, a verdict out.
"""

from __future__ import annotations

import re
from tokenize import TokenError
from typing import Any

from pint.errors import PintError

from app.services.units import get_unit_registry

# Words that end the unit after a value, though Pint reads some as units ("in" an inch,
# "a" a year, "at" an atmosphere).
_PROSE = frozenset(
    {"a", "an", "and", "as", "at", "by", "for", "if", "in", "is", "of", "on", "or", "so", "the"}
    | {"to", "with", "where", "find", "what", "calculate", "use", "take", "given"}
)
_WRITTEN = str.maketrans({"Ω": "ohm", "·": "*", "⋅": "*", "²": "**2", "³": "**3", "^": "**"})
_TOKENS_AFTER = 4


def is_its_own_kind(after: str, unit: str) -> bool:
    """The text after a value writes no unit, or one of ``unit``'s dimension."""
    return own_unit_length(after, unit) is not None


def own_unit_length(after: str, unit: str) -> int | None:
    """How many characters of ``after`` write the value's unit when it is ``unit``'s kind (0
    for none written), or None when they write a unit of another kind."""
    tokens: list[str] = []
    ends: list[int] = []
    for found in re.finditer(r"\S+", after):
        if len(tokens) == _TOKENS_AFTER:
            break
        token = found.group()
        # A question ending on the unit ("… T m/A?") ends it as a full stop does (review).
        word = token.rstrip(".,;:)?!]")
        if not word or word.lower() in _PROSE:
            break
        tokens.append(word.translate(_WRITTEN).replace("⁻¹", "**-1"))
        ends.append(found.start() + len(word))
        if word != token:
            break
    own = _dimension(unit)
    for size in range(len(tokens), 0, -1):
        written = [_dimension(form) for form in _forms(tokens[:size])]
        if any(found is not None for found in written):
            return ends[size - 1] if own in written else None
    return 0


def _forms(tokens: list[str]) -> tuple[str, ...]:
    """The unit as written, and with all after a "/" under it ("J/mol K" is J/(mol·K))."""
    plain = " ".join(tokens)
    head, slash, tail = plain.partition("/")
    return (plain, f"{head}/({tail})") if slash and " " in tail.strip() else (plain,)


def _dimension(unit: str) -> Any:
    try:
        return get_unit_registry().parse_units(unit).dimensionality
    except (PintError, AttributeError, TypeError, ValueError, SyntaxError, TokenError):
        return None
