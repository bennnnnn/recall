"""The one gate every physics reading passes: a law never shows a default it filled (g, the
speed of sound, water's density, a constant's own value) over a value the question states
(``extractors.stated_constant``, ``expression.stated_constants``)."""

from __future__ import annotations

import logging
import math

from app.modules.physics.expression import stated_constant_values
from app.modules.physics.extractors.stated_constant import SETTINGS, stated_value, unread
from app.modules.physics.schemas import PhysicsIntent
from app.services.solving import SolveServiceError

logger = logging.getLogger(__name__)


def fills_a_default(intent: PhysicsIntent, text: str) -> bool:
    """``intent`` holds a setting's default (or a constant's own value) where ``text`` states
    another for it, or states one this reader cannot read: the one gate every reading passes
    (``request.complete_physics_intent``), so no law ever shows its default checked over the
    question's own value, whichever reader filled it."""
    from app.modules.physics.solvers.si import PARAM_SI_DIMENSIONS, params_in_si

    try:
        si = params_in_si(intent)
    except SolveServiceError:
        return False
    kinds = {name: _kind(PARAM_SI_DIMENSIONS.get(name, "")) for name in si}
    for setting in SETTINGS:
        kind = _kind(PARAM_SI_DIMENSIONS.get(setting.key, ""))
        own = [value for name, value in si.items() if kind is not None and kinds[name] == kind]
        if not own:
            continue  # the law fills no value of the setting's kind
        if unread(text, setting):
            return True
        if _over(own, setting.default, stated_value(text, setting)):
            return True
    for default, stated, unit in stated_constant_values(text):
        kind = _kind(unit)
        own = [value for name, value in si.items() if kind is not None and kinds[name] == kind]
        if _over(own, default, stated):
            return True
    return False


def _over(own: list[float], default: float, stated: float | None) -> bool:
    """The default is among ``own`` and the stated value, another, is not."""
    if stated is None or _same(stated, default):
        return False
    return any(_same(value, default) for value in own) and not any(
        _same(value, stated) for value in own
    )


def _same(one: float, two: float) -> bool:
    return math.isclose(abs(one), abs(two), rel_tol=1e-9)


def _kind(unit: str) -> object | None:
    from app.services.units import get_unit_registry

    if not unit:
        return None
    try:
        return get_unit_registry()(unit).dimensionality
    except Exception as exc:  # pint: a unit it cannot read has no kind to hold a default to
        logger.info("stated setting: a unit not read (%s)", type(exc).__name__)
        return None
