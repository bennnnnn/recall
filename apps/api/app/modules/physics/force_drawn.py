"""Ground an isolated block's free-body picture in its checked incline solve.

Apply after reading the picture. The physics reader calls force_picture itself,
so reading the solve inside that function would recurse.
"""

from __future__ import annotations

from dataclasses import replace

from app.modules.physics.force_pictures import ForcePicture, force_picture, picture_note
from app.services.solving import SolveServiceError, VerifiedPhysicsBlock


def sliding(picture: ForcePicture, text: str) -> ForcePicture:
    """Use the same checked motion and force magnitudes as the acceleration answer.

    An applied force, a second body, or inconsistent set of givens cannot be
    replaced by the solver's isolated block.
    """
    from app.modules.physics.scene_drawing.setup import setup_readings
    from app.modules.physics.solver import solve_physics

    original = picture.spec
    if (
        original.type != "incline"
        or original.vectors
        or picture.also
        or len(original.bodies) != 1
        or original.bodies[0].path[0] != original.bodies[0].path[-1]
    ):
        return picture
    matches = [
        r
        for r in setup_readings(text)
        if r.physics_op in {"incline_acceleration", "incline_sliding"}
    ]
    if not matches or any(
        (r.physics_params, r.physics_units) != (matches[0].physics_params, matches[0].physics_units)
        for r in matches[1:]
    ):
        return picture
    try:
        scenes = solve_physics(matches[0]).simulation_specs
    except (SolveServiceError, ValueError, ArithmeticError):
        return picture
    if len(scenes) != 1:
        return picture
    scene = scenes[0]
    if (
        scene.type != original.type
        or scene.incline_deg != original.incline_deg
        or set(scene.arrows) != set(original.arrows)
        or scene.vectors
        or not scene.bodies
    ):
        return picture
    return replace(picture, spec=scene)


def force_picture_block(text: str) -> VerifiedPhysicsBlock | None:
    """A turn's picture with no solve behind it: the scene, and no answer or card."""
    picture = force_picture(text)
    if picture is None:
        from app.modules.physics.scene_drawing.machines import lever_picture_block

        return lever_picture_block(text)
    picture = sliding(picture, text)
    return VerifiedPhysicsBlock(
        text=picture_note(picture.shows),
        subject="physics",
        canonical_fence=picture.spec.model_dump(),
        canonical_fences=[spec.model_dump() for spec in picture.also],
        allow_direct=False,
        picture_only=True,
    )
