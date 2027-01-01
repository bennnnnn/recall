"""The same role assignments constrain the picture read and bind its result."""

import math
from collections.abc import Iterator
from itertools import product

from app.modules.physics.scene_drawing.values import dimension_of
from app.services.law_binding.givens import Given


def _fits(name: str, dimension: str | None, given: Given) -> bool:
    if dimension is not None:
        return given.dimension == dimension and given.si is not None
    if name == "ends" and given.value != 2:
        return False
    return not given.unit or (name == "cycles" and given.dimension == "dimensionless")


def role_orders(givens: list[Given], units: dict[str, str]) -> Iterator[tuple[str, ...]]:
    """Each layout has a fixed number of slots. Offer only complete assignments."""
    if len(units) != len(givens):
        return
    dimensions = {key: dimension_of(unit) for key, unit in units.items()}
    if any(unit and dimensions[name] is None for name, unit in units.items()):
        return
    options = [[name for name, dim in dimensions.items() if _fits(name, dim, g)] for g in givens]
    for order in product(*options):
        if set(order) == units.keys():
            yield order


def measurements(
    roles: list[str], givens: list[Given], units: dict[str, str]
) -> dict[str, float] | None:
    """Keep measurements and counts in their own input order.

    A reader may list written counts separately from the measured quantities.
    With distinct physical dimensions the units alone identify each role.
    """
    if len(roles) != len(units) or set(roles) != units.keys():
        return None
    unique = all(units.values()) and len({dimension_of(u) for u in units.values()}) == len(units)
    groups = sorted(roles, key=lambda role: bool(units[role]))
    for order in role_orders(givens, units):
        if not unique and sorted(order, key=lambda role: bool(units[role])) != groups:
            continue
        held = {}
        for name, given in zip(order, givens, strict=True):
            value = given.si if units[name] else given.value
            if value is None or not math.isfinite(value):
                return None
            held[name] = value
        return held
    return None
