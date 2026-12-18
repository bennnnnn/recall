"""A force picture as it is drawn: a block that slides on a slope drawn sliding.

Whether it slides is the server's own solve's to say.

"a 20 kg box sits on a 25° ramp. μs = 0.4. does it slide?" was answered "Yes, it starts
sliding." beside a picture of the box standing still on the slope (physics round,
2026-12-17, T3 #4). The question's own reading (``incline_sliding``) decides it: tan θ
against μs, as the answer does. A block that slides is drawn sliding; its pace comes from
the static coefficient, the least it can speed up by (the kinetic one, never stated in
such a question, is no larger), and the slide stops half-way down as every incline's does.

Applied to a picture being drawn, never in ``force_picture`` itself: the physics reader asks
that whether a line is physics, and this asks the reader.
"""

from __future__ import annotations

import math
from dataclasses import replace

from app.modules.physics.force_pictures import ForcePicture, force_picture, picture_note
from app.services.solving import VerifiedPhysicsBlock

_G = 9.81


def slide_acceleration(text: str) -> float | None:
    """The acceleration a block the question asks "does it slide?" of is drawn with, or
    None when the question is no such ask or the block stays put."""
    from app.modules.physics.extract import extract_physics_intent

    intent = extract_physics_intent(text)
    if intent is None or intent.physics_op != "incline_sliding":
        return None
    params = intent.physics_params or {}
    angle, mu_s = params.get("angle"), params.get("mu_s")
    if angle is None or mu_s is None or not 0.0 < angle < 90.0 or mu_s < 0.0:
        return None
    theta = math.radians(angle)
    accel = params.get("g", _G) * (math.sin(theta) - mu_s * math.cos(theta))
    return accel if accel > 1e-9 else None


def sliding(picture: ForcePicture, text: str) -> ForcePicture:
    """``picture`` with its block sliding down the slope when the question's block slides;
    as it was otherwise (a held block, a level surface, no such ask)."""
    from app.modules.physics.solvers.friction import incline_scene

    spec = picture.spec
    if spec.type != "incline" or spec.incline_deg is None or not spec.bodies:
        return picture
    if spec.bodies[0].path[0] != spec.bodies[0].path[-1]:
        return picture
    accel = slide_acceleration(text)
    if accel is None:
        return picture
    slid = incline_scene(spec.incline_deg, mu=0.0, accel=accel)
    if not slid:
        return picture
    body = spec.bodies[0].model_copy(update={"path": slid[0].bodies[0].path})
    moved = spec.model_copy(update={"bodies": [body, *spec.bodies[1:]]})
    return replace(picture, spec=moved)


def force_picture_block(text: str) -> VerifiedPhysicsBlock | None:
    """A turn's picture with no solve behind it: the scene, and no answer or card."""
    picture = force_picture(text)
    if picture is None:
        return None
    picture = sliding(picture, text)
    return VerifiedPhysicsBlock(
        text=picture_note(picture.shows),
        subject="physics",
        canonical_fence=picture.spec.model_dump(),
        canonical_fences=[spec.model_dump() for spec in picture.also],
        allow_direct=False,
    )
