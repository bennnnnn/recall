"""Interface paths for a known transmitted angle or a supercritical incident ray."""

from __future__ import annotations

import math
import re

from app.modules.physics.display import given_number, plain_number
from app.modules.physics.givens import PHYSICS_UNITS
from app.modules.physics.scene_drawing.guards import angle_role, invalid_interface
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solvers.optics_scenes import interface_scene
from app.services.law_binding.fit import read_givens

_INDEX = re.compile(
    r"\b(?:n[12]?|(?:refractive )?index|index of refraction)\s*(?:=|is|of|:)?\s*$", re.I
)
_NORMAL = re.compile(r"\b(?:(?:to|from|with) (?:the )?normal)\b", re.I)


def reflected_ray(stated: Stated) -> SimulationBlockSpec | None:
    """Decide which ray the angle belongs to before testing the critical angle."""
    text = stated.text
    # Read integer indices too (n = 1). A drawing request can repeat the same angle.
    givens = read_givens(text, PHYSICS_UNITS)
    angles = [g for g in givens if g.dimension == dimension_of("degrees")]
    indices = [g for g in givens if not g.unit and _INDEX.search(text[: g.start])]
    if len(indices) != 2 or not angles or len(angles) + 2 != len(givens):
        return None
    source, target = indices
    theta = angles[0].si
    if theta is None or not 0 < theta < math.pi / 2 or any(a.si != theta for a in angles):
        return None
    role = angle_role(stated, angles[0])
    if any(angle_role(stated, a) not in (None, role) for a in angles[1:]):
        return None
    if role == "outgoing" or (role is None and not _NORMAL.search(stated.sentence(angles[0]))):
        return None
    if any(
        invalid_interface(stated, {"index_from": source, "index": target, "angle": a})
        for a in angles
    ):
        return None
    n1, n2 = source.value, target.value
    if not all(math.isfinite(n) and n >= 1 for n in (n1, n2)):
        return None
    deg = math.degrees(theta)
    media = (f"n = {given_number(n1)}", f"n = {given_number(n2)}")
    shown = plain_number(deg)
    if role == "refraction":
        sine = (n2 / n1) * math.sin(theta)
        if not 0 < sine < 1:
            return None
        incident = math.degrees(math.asin(sine))
        return interface_scene(
            incident,
            deg,
            media,
            asked="incident",
            alt=f"Incidence {plain_number(incident)}°, refraction {shown}° from the normal.",
        )[0]
    # At the critical angle the transmitted ray grazes the boundary.
    if n1 * math.sin(theta) <= n2 or math.isclose(n1 * math.sin(theta), n2, rel_tol=1e-12):
        return None
    return interface_scene(
        deg,
        None,
        media,
        asked="incident" if role == "reflection" else "reflected",
        alt=(
            f"At {shown}° from the normal, light undergoes total internal reflection "
            f"at the boundary from {media[0]} to {media[1]}. The reflected angle is {shown}°."
        ),
    )[0]
