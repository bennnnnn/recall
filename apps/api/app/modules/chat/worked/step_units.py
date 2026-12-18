"""Whether a step converts a unit rather than works arithmetic: "7200 m = 7.2 km", "π rad =
180°", "4.8e-19 J = 3 eV" (``working_check``; review, #2520). Pure: TeX in, a verdict out.
"""

from __future__ import annotations

import math
import re

# A result in a prefixed unit the working did not use (7200 m = 7.2 km, 4.52e6 J = 4.5 MJ)
# is a conversion, not arithmetic to check.
_PREFIXED_UNIT = re.compile(r"\\(?:text|mathrm)\s*\{\s*([kMGmµμnpc][A-Za-z]+)")
# Units that only start with a prefix's letter: "4 g / 2.016 g/mol = 1.984 mol" is a division,
# never a step to millis.
_NOT_PREFIXED = frozenset({"mol", "min", "mph", "mmHg", "cal", "cd", "mi", "mile", "miles"})


def converts_unit(left_tex: str, right_tex: str) -> bool:
    """The result is in a prefixed unit the working never wrote, or in another unit of a
    measure the working wrote in: "π rad = 180°", "4.8e-19 J = 3 eV" (review, #2520)."""
    left_units = set(_PREFIXED_UNIT.findall(left_tex))
    prefixed = (unit for unit in _PREFIXED_UNIT.findall(right_tex) if unit not in _NOT_PREFIXED)
    if any(unit not in left_units for unit in prefixed):
        return True
    left_kinds, right_kinds = _unit_kinds(left_tex), _unit_kinds(right_tex)
    return any(
        kind in left_kinds and left_kinds[kind] != units for kind, units in right_kinds.items()
    )


# Units of one measure a working converts between, by the measure.
_KINDS: dict[str, frozenset[str]] = {
    "angle": frozenset({"rad", "deg", "°", "\\circ", "degrees", "radians"}),
    "energy": frozenset({"J", "kJ", "MJ", "GJ", "eV", "keV", "MeV", "cal", "kcal", "Wh", "kWh"}),
    "time": frozenset({"s", "ms", "min", "hr", "h", "minutes", "hours", "seconds"}),
    "length": frozenset({"m", "cm", "mm", "km", "nm", "ft", "in", "mi"}),
}
_UNIT_TOKEN = re.compile(r"\\(?:text|mathrm)\s*\{([^{}]*)\}|(°|\\circ)")


def _unit_kinds(tex: str) -> dict[str, frozenset[str]]:
    """The units a side writes, by the measure each is of."""
    found: dict[str, set[str]] = {}
    for match in _UNIT_TOKEN.finditer(tex):
        unit = (match.group(1) or match.group(2) or "").strip()
        for kind, units in _KINDS.items():
            if unit in units:
                found.setdefault(kind, set()).add(unit)
    return {kind: frozenset(units) for kind, units in found.items()}


# A unit's factor other than a power of ten: minutes, hours, days and years in seconds or one
# another, m/s and km/h, a kilowatt-hour, calories, miles, inches, feet, an electronvolt.
_UNIT_FACTORS = (
    60.0,
    3600.0,
    3.6,
    3.6e6,
    24.0,
    365.0,
    4.184,
    1.609344,
    2.54,
    0.3048,
    1.602176634e-19,
)


def unit_factor(factor: float) -> bool:
    """``factor`` turns a value into another unit: a power of ten (a prefix, m³ in litres) or
    one of the factors above, either way up."""
    if factor <= 0:
        return False
    power = math.log10(factor)
    if round(power) != 0 and math.isclose(power, round(power), abs_tol=1e-9):
        return True
    return any(
        math.isclose(factor, known, rel_tol=1e-4) or math.isclose(factor, 1 / known, rel_tol=1e-4)
        for known in _UNIT_FACTORS
    )
