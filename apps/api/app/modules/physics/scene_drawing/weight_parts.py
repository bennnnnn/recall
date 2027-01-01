"""A block's weight on a slope resolved into its two components, drawn on the slope's picture.

"Draw a free-body diagram showing ... the components of gravitational force parallel and
perpendicular to the incline" is what a textbook draws beside nearly every incline problem:
mg, N and f, and mg split into mg sin θ down the slope and mg cos θ into it. The slope's
picture (``solvers.friction.incline_scene``) draws the forces; a read that says the question
asks for the components (``"components": true``) adds the two parts, after the forces, the
part along the slope first. Each is drawn along its own direction at its share of mg (sin θ,
cos θ of the slope's angle) and labelled with the stated angle; given the block's mass and g
(the incline scene passes the reader's), with its size in newtons too. The forces block passes
neither, so its parts carry symbols only, and a slope whose angle the question did not give
(its arc lettered θ) gets "mg sin θ" and "mg cos θ" with no number. A picture of anything but a
block on a slope gets none.
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.modules.physics.display import GIVEN_FIGURES, plain_number
from app.modules.physics.schemas import SimulationBlockSpec, SimulationVector

_INCLINE = "incline"
# Already drawn: the part along the slope a solve asked for ("mg sin θ = 49.05 N").
_ALONG = "mg sin"
# ``SimulationVector.label``'s most characters.
_LABEL_MAX = 24
_THETA = "θ"


def with_weight_parts(
    spec: SimulationBlockSpec, mass: float | None = None, g: float | None = None
) -> SimulationBlockSpec:
    """``spec`` with its block's weight resolved along and into the slope; ``spec`` as it is
    when it is no slope's picture. ``mass`` in kg and ``g`` in m/s² label the parts' sizes."""
    if spec.type != _INCLINE or not spec.incline_deg or not spec.bodies:
        return spec
    deg = abs(spec.incline_deg)
    theta = math.radians(deg)
    shown = f"{plain_number(deg, GIVEN_FIGURES)}°"
    # A slope drawn at a stand-in angle (the question gave none) has its arc lettered θ: the
    # parts carry θ and no number, never the stand-in's (review of #2613).
    stated = any(angle.label == shown for angle in spec.angles)
    if not stated:
        shown, mass = _THETA, None
    weight = mass * g if mass and g else None
    # The slope falls to the right: down it is (cos θ, -sin θ), into it (-sin θ, -cos θ).
    parts = [
        ("sin", math.sin(theta), (math.cos(theta), -math.sin(theta))),
        ("cos", math.cos(theta), (-math.sin(theta), -math.cos(theta))),
    ]
    drawn = [v for v in spec.vectors if not (v.label or "").startswith(_ALONG)]
    stage = 1 + max((v.stage for v in drawn if v.stage is not None), default=-1)
    vectors = list(drawn)
    for offset, (trig, share, (dx, dy)) in enumerate(parts):
        size = f" = {plain_number(weight * share)} N" if weight else ""
        # The longest label an arrow carries; past it, the size, then the angle, give way.
        labels = (f"mg {trig} {shown}{size}", f"mg {trig} {shown}", f"mg {trig} {_THETA}")
        vectors.append(
            SimulationVector(
                anchor=[0.0, 0.0],
                dx=round(dx * share, 6),
                dy=round(dy * share, 6),
                label=next(label for label in labels if len(label) <= _LABEL_MAX),
                role="result",
                body=0,
                stage=min(stage + offset, 5),
            )
        )
    return spec.model_copy(update={"vectors": vectors})


_SENTENCE = re.compile(r"[?!\n]|\.(?=\s|$)")
_A_PICTURE = re.compile(r"\b(?:draw|sketch|diagram|picture|show)\b", re.IGNORECASE)
_THE_WEIGHT = re.compile(r"\b(?:weight|gravity|gravitational|mg)\b", re.IGNORECASE)
_IN_PARTS = re.compile(r"\b(?:components?|resolv(?:e|ed|ing)|split)\b", re.IGNORECASE)


def asks_for_weight_parts(text: str) -> bool:
    """The question asks for a picture, and for the weight in its components."""
    return _A_PICTURE.search(text) is not None and any(
        _THE_WEIGHT.search(sentence) and _IN_PARTS.search(sentence)
        for sentence in _SENTENCE.split(text)
    )


def solved_weight_parts(
    fences: list[dict[str, Any]], mass: float | None, g: float
) -> list[dict[str, Any]]:
    """A solve's own slope with the weight's parts added: no other drawing follows it."""
    return [
        with_weight_parts(SimulationBlockSpec.model_validate(fence), mass, g).model_dump()
        if fence.get("type") == _INCLINE
        else fence
        for fence in fences
    ]
