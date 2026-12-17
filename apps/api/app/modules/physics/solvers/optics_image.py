"""A mirror's or a lens's image, its place and its size, real is positive
(``extractors.optics_image``).

The working is the school book's: the focal length signed by the element (+ for a concave
mirror or a converging lens, - for a convex mirror or a diverging lens), 1/d_i = 1/f - 1/d_o,
then m = -d_i/d_o and h_i = m h_o. The card gives each as a size with what its sign means
in words (30 cm, virtual, behind the mirror; 12 cm, upright and magnified), so it reads the
same in any convention.
"""

from __future__ import annotations

import math

from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solvers.results import PhysicsResult, QuantityResult
from app.services.solving import SolveServiceError


def _side(*, real: bool, mirror: bool) -> str:
    if mirror:
        return "real, in front of the mirror" if real else "virtual, behind the mirror"
    return "real, on the far side of the lens" if real else "virtual, on the object's side"


def _size(m: float) -> str:
    turned = "inverted" if m < 0 else "upright"
    if math.isclose(abs(m), 1.0, rel_tol=1e-9):
        return f"{turned}, the same size"
    return f"{turned}, {'magnified' if abs(m) > 1 else 'diminished'}"


def _num(value: float) -> str:
    return f"{value:.4g}"


def solve_image_place_and_size(intent: PhysicsIntent, p: dict[str, float]) -> PhysicsResult:
    """The image's distance and its height (or its magnification, with no height given)."""
    given = intent.physics_params or {}
    units = intent.physics_units or {}
    unit = units.get("d_obj", "m")
    if unit in ("cm", "mm") and units.get("focal") == unit:
        size, obj, height = given.get("focal", 0.0), given.get("d_obj", 0.0), given.get("h_obj")
    else:  # any other unit is worked in SI, metres
        unit = "m"
        size, obj, height = p.get("focal", 0.0), p.get("d_obj", 0.0), p.get("h_obj")
    if size <= 0 or obj <= 0:
        raise SolveServiceError("an image needs a focal length and a real object")
    mirror, diverging = given.get("mirror") == 1.0, given.get("diverging") == 1.0
    focal = -size if diverging else size
    if math.isclose(obj, focal):
        raise SolveServiceError("an object at the focal point forms no image")
    image = obj * focal / (obj - focal)
    m = -image / obj
    real = image > 0
    f_, o_, i_ = (rf"{_num(v)}\,\mathrm{{{unit}}}" for v in (focal, obj, image))
    rows = [
        rf"\frac{{1}}{{d_i}} = \frac{{1}}{{{f_}}} - \frac{{1}}{{{o_}}}",
        rf"d_i = {i_}",
        rf"m = -\frac{{d_i}}{{d_o}} = -\frac{{{i_}}}{{{o_}}} = {_num(m)}",
    ]
    quantities = [
        QuantityResult(
            "d_i", abs(image), unit, detail=_side(real=real, mirror=mirror), signed_value=image
        )
    ]
    formulas = [r"\frac{1}{f} = \frac{1}{d_o} + \frac{1}{d_i}", r"m = -\frac{d_i}{d_o}"]
    if given.get("magnification") == 1.0:
        quantities.append(QuantityResult("m", abs(m), "", detail=_size(m), signed_value=m))
    if height and given.get("height") == 1.0:
        h_img = m * height
        rows.append(
            rf"h_i = m h_o = {_num(m)} \times {_num(height)}\,\mathrm{{{unit}}} = "
            rf"{_num(h_img)}\,\mathrm{{{unit}}}"
        )
        formulas.append(r"h_i = m h_o")
        quantities.append(
            QuantityResult("h_i", abs(h_img), unit, detail=_size(m), signed_value=h_img)
        )
    return PhysicsResult(
        answer=rows[1],
        formulas=tuple(formulas),
        substitutions=tuple(rows),
        quantities=tuple(quantities),
    )
