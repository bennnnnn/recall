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
    """Signed focal length places F in front of (+) or behind (-) the mirror."""
    if u <= 0 or f == 0 or (f > 0 and u >= f):
        return []
    far = u * f / (f - u)
    if not math.isclose(abs(v), far, rel_tol=1e-3):
        return []
    convex = f < 0
    h = 0.35 * min(u, abs(f))
    hi = h * far / u
    back = max(u, abs(f)) * 1.4
    reflected = h * (1 - back / f)
    rays = [
        # The reflected ray or its extension passes through the focus.
        OpticsRay(points=[[-u, h], [0.0, h], [-back, reflected]]),
        OpticsRay(points=[[0.0, h], [far, hi]], virtual=True),
        # At the vertex, back at the mirrored angle.
        OpticsRay(points=[[-u, h], [0.0, 0.0], [-back, -h * back / u]]),
        OpticsRay(points=[[0.0, 0.0], [far, hi]], virtual=True),
    ]
    shown_u, shown_v = _labels(u, far, unit)
    reach = max(hi, abs(reflected), h * back / u) * 1.15
    shape, size = ("convex", "smaller") if convex else ("concave", "magnified")
    return [
        SimulationBlockSpec(
            type="rays",
            title="Ray Diagram",
            title_key="mirror",
            optics=OpticsSpec(
                element="convex_mirror" if convex else "concave_mirror",
                focal=abs(f),
                object=OpticsArrow(x=-u, height=h, label=f"dₒ = {shown_u}"),
                image=OpticsArrow(x=far, height=hi, label=f"dᵢ = {shown_v}", virtual=True),
                rays=rays,
            ),
            x_min=-back,
            x_max=max(far, -f) * 1.15,
            y_min=-reach,
            y_max=reach,
            alt=(
                f"An object {shown_u} in front of a {shape} mirror of focal length "
                f"{plain_number(abs(f), GIVEN_FIGURES)} {unit} makes a "
                f"virtual, upright, {size} image {shown_v} behind it."
            ),
        )
    ]


def diverging_lens_scene(u: float, f: float, v: float, unit: str) -> list[SimulationBlockSpec]:
    """A diverging lens: the ray parallel to the axis leaves as if from the near focal point,
    the ray aimed at the far focal point leaves parallel to the axis, and the ray through
    the centre goes straight on; traced back, dashed, they meet at the upright, smaller,
    virtual image on the object's side. "draw the ray diagram" after a diverging lens's
    image was worked out got "I couldn't draw this diagram." (physics round, 2026-12-17,
    T10 #7): only a converging lens was drawn. ``f`` is the focal length's size."""
    if not (u > 0 and f > 0):
        return []
    far = u * f / (u + f)
    if not math.isclose(abs(v), far, rel_tol=1e-3):
        return []
    h = 0.35 * u
    hi = h * far / u
    reach_x = f * 1.2
    rays = [
        # Parallel to the axis, then away from the near focal point.
        OpticsRay(points=[[-u, h], [0.0, h], [reach_x, h * (1 + reach_x / f)]]),
        OpticsRay(points=[[0.0, h], [-far, hi]], virtual=True),
        # Straight through the centre: the image's tip is on it.
        OpticsRay(points=[[-u, h], [0.0, 0.0], [reach_x, -h * reach_x / u]]),
        # Aimed at the far focal point, then parallel to the axis.
        OpticsRay(points=[[-u, h], [0.0, hi], [reach_x, hi]]),
        OpticsRay(points=[[0.0, hi], [-far, hi]], virtual=True),
    ]
    shown_u, shown_v = _labels(u, far, unit)
    top = h * (1 + reach_x / f) * 1.1
    bottom = max(h * reach_x / u, 0.3 * h) * 1.2
    return [
        SimulationBlockSpec(
            type="rays",
            title="Ray Diagram",
            title_key="lens",
            optics=OpticsSpec(
                element="diverging_lens",
                focal=f,
                object=OpticsArrow(x=-u, height=h, label=f"dₒ = {shown_u}"),
                image=OpticsArrow(x=-far, height=hi, label=f"dᵢ = {shown_v}", virtual=True),
                rays=rays,
            ),
            x_min=-max(u, f) * 1.15,
            x_max=reach_x,
            y_min=-bottom,
            y_max=top,
            alt=(
                f"An object {shown_u} from a diverging lens of focal length "
                f"{plain_number(f, GIVEN_FIGURES)} {unit} makes a virtual, upright, smaller "
                f"image {shown_v} from the lens on the object's side."
            ),
        )
    ]
