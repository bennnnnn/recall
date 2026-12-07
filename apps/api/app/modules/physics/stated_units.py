"""Whether the unit written after a stated value is a constant's own kind.

"R = 8.3 Ω" is a resistance and "k = 9.0e9 N/m" a spring's stiffness, never the gas
constant or Coulomb's: a value is a constant's only with no unit after it or one of the
constant's own dimension (review of #2896). Pure: text in, a verdict out.
"""

from __future__ import annotations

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
    tokens: list[str] = []
    for token in after.split()[:_TOKENS_AFTER]:
        word = token.rstrip(".,;:)")
        if not word or word.lower() in _PROSE:
            break
        tokens.append(word.translate(_WRITTEN).replace("⁻¹", "**-1"))
        if word != token:
            break
    own = _dimension(unit)
    for size in range(len(tokens), 0, -1):
        written = [_dimension(form) for form in _forms(tokens[:size])]
        if any(found is not None for found in written):
            return own in written
    return True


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
