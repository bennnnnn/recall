"""Keep the stated physical setup when several setups share the same scalar equation."""

from __future__ import annotations

import math
import re

from app.modules.physics.extractors.surface_gravity import stated_gravity
from app.modules.physics.force_mentions import unexcluded_air_resistance
from app.modules.physics.scene_drawing.guards import names_concave_mirror
from app.modules.physics.schemas import PhysicsIntent

_VERTICAL_RELEASE = re.compile(
    r"\b(?:falls?|falling|dropped) (?:freely |vertically )?from rest\b", re.I
)


def with_scene_setup(intent: PhysicsIntent, text: str) -> PhysicsIntent:
    params = intent.physics_params or {}
    if (
        intent.physics_op == "mirror_focal_length"
        and "radius_curvature" in params
        and names_concave_mirror(text)
    ):
        return intent.model_copy(update={"scene_setup": "concave_mirror"})
    if (
        intent.physics_op == "suvat_distance"
        and params.get("u") == 0
        and _VERTICAL_RELEASE.search(text)
        and not re.search(r"\b(?:graph|plot|chart)\b", text, re.I)
    ):
        gravity = stated_gravity(text)
        if (
            gravity
            and math.isclose(abs(params.get("a", 0)), gravity)
            and not unexcluded_air_resistance(text.lower())
            and not re.search(r"\b(?:incline|slope|ramp|parachute)\b", text, re.I)
        ):
            return intent.model_copy(update={"scene_setup": "vertical_drop"})
    return intent
