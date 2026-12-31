"""A supercritical ray has a reflected path even though no refraction angle exists."""

from __future__ import annotations

import math
import re

from app.modules.physics.display import given_number, plain_number
from app.modules.physics.givens import PHYSICS_UNITS
from app.modules.physics.scene_drawing.guards import GUARDS
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solvers.optics_scenes import interface_scene
from app.services.law_binding.fit import read_givens

_INDEX = re.compile(
    r"\b(?:n[12]?|(?:refractive )?index|index of refraction)\s*(?:=|is|of|:)?\s*$", re.I
)
_INCIDENCE = re.compile(
    r"\b(?:angle of incidence|inciden(?:t|ce) angle|(?:to|from|with) (?:the )?normal)\b", re.I
)


def reflected_ray(stated: Stated) -> SimulationBlockSpec | None:
    """Only a single incident angle and two ordered, explicit indices define this path."""
    text = stated.text
    if not _INCIDENCE.search(text):
        return None
    # Read integer indices too (n = 1). A drawing request can repeat the same angle.
    givens = read_givens(text, PHYSICS_UNITS)
    angles = [g for g in givens if g.dimension == dimension_of("degrees")]
    indices = [g for g in givens if not g.unit and _INDEX.search(text[: g.start])]
    if len(indices) != 2 or not angles or len(angles) + 2 != len(givens):
        return None
    source, target = indices
    incidence = angles[0]
    theta = incidence.si
    if theta is None or not 0 < theta < math.pi / 2 or any(a.si != theta for a in angles):
        return None
    if not _INCIDENCE.search(stated.sentence(incidence)):
        return None
    if any(
        GUARDS["refraction"](stated, {"index_from": source, "index": target, "angle": a})
        for a in angles
    ):
        return None
    n1, n2 = source.value, target.value
    if not 1 <= n2 < n1 or not math.isfinite(n1):
        return None
    # At the critical angle the transmitted ray grazes the boundary.
    if n1 * math.sin(theta) <= n2 or math.isclose(n1 * math.sin(theta), n2, rel_tol=1e-12):
        return None
    deg = math.degrees(theta)
    media = (f"n = {given_number(n1)}", f"n = {given_number(n2)}")
    shown = plain_number(deg)
    return interface_scene(
        deg,
        None,
        media,
        asked="reflected",
        alt=(
            f"At {shown}° from the normal, light undergoes total internal reflection "
            f"at the boundary from {media[0]} to {media[1]}. The reflected angle is {shown}°."
        ),
    )[0]
