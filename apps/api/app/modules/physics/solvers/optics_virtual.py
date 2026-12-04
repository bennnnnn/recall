"""Ray diagrams of a virtual image: an object inside the focal length of a converging lens
(a magnifying glass) or of a concave mirror (a shaving mirror).

"Show the ray diagram for an object 8 cm from a converging lens of focal length 12 cm" was
answered right (24 cm, virtual) with "I couldn't draw this diagram" (STEM round,
2026-12-03): the real-image diagrams draw only an object outside F. Here the rays leave the
element spreading apart, and each is traced back, dashed, to the upright image they seem to
come from, on the object's side of a lens and behind a mirror. Every point is worked out
here from u and f; the image distance is checked against the solve's.
"""

from __future__ import annotations

import math

from app.modules.physics.display import GIVEN_FIGURES, plain_number
from app.modules.physics.schemas import OpticsArrow, OpticsRay, OpticsSpec, SimulationBlockSpec


def _virtual_distance(u: float, f: float, v: float) -> float | None:
    """The virtual image's distance, |v| = u f / (f - u), when the object is inside F and
    the solve's distance is that one; None otherwise."""
    if not (0 < u < f):
        return None
    far = u * f / (f - u)
    return far if math.isclose(abs(v), far, rel_tol=1e-3) else None


def _labels(u: float, far: float, unit: str) -> tuple[str, str]:
    return f"{plain_number(u, GIVEN_FIGURES)} {unit}", f"{plain_number(far)} {unit}"


def virtual_lens_scene(u: float, f: float, v: float, unit: str) -> list[SimulationBlockSpec]:
    """A converging lens with its object inside F: the ray parallel to the axis bends
    through the far focal point, the ray through the centre goes straight on, and both are
    traced back to the upright, magnified image on the object's side."""
    far = _virtual_distance(u, f, v)
    if far is None:
        return []
    h = 0.35 * u
    hi = h * far / u
    reach_x = max(far, f) * 1.4
    rays = [
        # Parallel to the axis, then through the far focal point and on.
        OpticsRay(points=[[-u, h], [0.0, h], [reach_x, h * (1 - reach_x / f)]]),
        OpticsRay(points=[[0.0, h], [-far, hi]], virtual=True),
        # Straight through the centre.
        OpticsRay(points=[[-u, h], [0.0, 0.0], [reach_x, -h * reach_x / u]]),
        OpticsRay(points=[[-u, h], [-far, hi]], virtual=True),
    ]
    shown_u, shown_v = _labels(u, far, unit)
    reach = max(hi, h * reach_x / u) * 1.15
    return [
        SimulationBlockSpec(
            type="rays",
            title="Ray Diagram",
            title_key="lens",
            optics=OpticsSpec(
                element="converging_lens",
                focal=f,
                object=OpticsArrow(x=-u, height=h, label=f"dₒ = {shown_u}"),
                image=OpticsArrow(x=-far, height=hi, label=f"dᵢ = {shown_v}", virtual=True),
                rays=rays,
            ),
            x_min=-max(far, f) * 1.15,
            x_max=reach_x,
            y_min=-reach,
            y_max=reach,
            alt=(
                f"An object {shown_u} from a lens of focal length "
                f"{plain_number(f, GIVEN_FIGURES)} {unit}, inside its focal length, makes a "
                f"virtual, upright, magnified image {shown_v} from the lens on the object's side."
            ),
        )
    ]


def virtual_mirror_scene(u: float, f: float, v: float, unit: str) -> list[SimulationBlockSpec]:
    """A concave mirror (facing left) with its object inside F: the ray parallel to the
    axis reflects through F, the ray at the vertex reflects at the mirrored angle, and both
    are traced back behind the mirror to the upright, magnified image."""
    far = _virtual_distance(u, f, v)
    if far is None:
        return []
    h = 0.35 * u
    hi = h * far / u
    back = max(u, f) * 1.4
    rays = [
        # Parallel to the axis, back through F and on.
        OpticsRay(points=[[-u, h], [0.0, h], [-back, h * (1 - back / f)]]),
        OpticsRay(points=[[0.0, h], [far, hi]], virtual=True),
        # At the vertex, back at the mirrored angle.
        OpticsRay(points=[[-u, h], [0.0, 0.0], [-back, -h * back / u]]),
        OpticsRay(points=[[0.0, 0.0], [far, hi]], virtual=True),
    ]
    shown_u, shown_v = _labels(u, far, unit)
    reach = max(hi, h * back / u) * 1.15
    return [
        SimulationBlockSpec(
            type="rays",
            title="Ray Diagram",
            title_key="mirror",
            optics=OpticsSpec(
                element="concave_mirror",
                focal=f,
                object=OpticsArrow(x=-u, height=h, label=f"dₒ = {shown_u}"),
                image=OpticsArrow(x=far, height=hi, label=f"dᵢ = {shown_v}", virtual=True),
                rays=rays,
            ),
            x_min=-back,
            x_max=far * 1.15,
            y_min=-reach,
            y_max=reach,
            alt=(
                f"An object {shown_u} in front of a concave mirror of focal length "
                f"{plain_number(f, GIVEN_FIGURES)} {unit}, inside its focal length, makes a "
                f"virtual, upright, magnified image {shown_v} behind it."
            ),
        )
    ]
