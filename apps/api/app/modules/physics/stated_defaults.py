"""The one gate every physics reading passes: a law never shows a default it filled (g, the
speed of sound, water's density, a constant's own value) over a value the question states
(``extractors.stated_constant``, ``expression.stated_constants``)."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from functools import cache

from app.modules.physics.expression import stated_constant_values
from app.modules.physics.extractors.stated_constant import (
    SETTINGS,
    Setting,
    stated_spans,
    stated_value,
    unread,
)
from app.modules.physics.schemas import PhysicsIntent
from app.services.solving import SolveServiceError

logger = logging.getLogger(__name__)


def fills_a_default(intent: PhysicsIntent, text: str) -> bool:
    """``intent`` holds a setting's default (or a constant's own value) where ``text`` states
    another for it, or states one this reader cannot read: the one gate every reading passes
    (``request.complete_physics_intent``), so no law ever shows its default checked over the
    question's own value, whichever reader filled it. A setting is held only in the inputs a
    law fills it into (``_filled_by``): "take g = 10 … accelerates at 9.81 m/s²" states the
    car's acceleration, never a g (review of #3118)."""
    from app.modules.physics.solvers.si import PARAM_SI_DIMENSIONS, params_in_si

    try:
        si = params_in_si(intent)
    except SolveServiceError:
        return False
    for setting in SETTINGS:
        own = [value for name, value in si.items() if name in _filled_by(setting)]
        if not own:
            continue  # the law fills no input with this setting
        if unread(text, setting):
            # A value written in a unit nothing reads: only a default filled in its place
            # is held against it ("4.2 kJ/kg K" read whole by the law's own reader stands).
            if any(_same(value, setting.default) for value in own):
                return True
            continue
        if _over(own, setting.default, stated_value(text, setting)):
            return True
    kinds = {name: _kind(PARAM_SI_DIMENSIONS.get(name, "")) for name in si}
    for default, stated, unit in stated_constant_values(text):
        kind = _kind(unit)
        own = [value for name, value in si.items() if kind is not None and kinds[name] == kind]
        if _over(own, default, stated):
            return True
    return False


def held_setting_spans(intents: Sequence[PhysicsIntent], text: str) -> list[tuple[int, int]]:
    """Where ``text`` states a setting these readings take as stated, or one no input of
    theirs takes: a setting, never a given competing with the law's own (``accounting``).
    One a law fills with another value is a given it left unread: "the density of water is 1
    g/cm³" read as 1 kg/m³ was exempted and checked 98.1 Pa for 98100 Pa (review of #3118)."""
    from app.modules.physics.solvers.si import params_in_si

    readings: list[dict[str, float]] = []
    for intent in intents:
        try:
            readings.append(params_in_si(intent))
        except SolveServiceError:
            return []
    from app.modules.physics.expression import law_constant_spans

    # A law's own constant ("h = 6.63e-34 J s") is a setting every solve takes as stated.
    spans: list[tuple[int, int]] = law_constant_spans(text)
    for setting in SETTINGS:
        own = [si[name] for si in readings for name in _filled_by(setting) if name in si]
        stated = stated_value(text, setting)
        if not own or (stated is not None and any(_same(value, stated) for value in own)):
            spans.extend(stated_spans(text, setting))
    return spans


@cache
def _filled_by(setting: Setting) -> frozenset[str]:
    """The inputs a law fills ``setting`` into: its own key, and every catalog input whose
    fallback is one of the setting's."""
    from app.modules.physics.catalog import CATALOG

    return frozenset(
        {setting.key}
        | {
            variable.name
            for spec in CATALOG.values()
            for variable in spec.variables
            if variable.fallback in setting.fallbacks
        }
    )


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
