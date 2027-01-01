"""Rebuild a one-dimensional velocity change from the checked problem's own data."""

from app.modules.physics.collision_words import collision_text
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.extractors.launch_direction import reversed_sense
from app.modules.physics.request import reversed_speed
from app.modules.physics.verified_answers import verified_display
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER, answer_header_and_value
from app.services.text.md_fence_scan import iter_fences


def matches_answer(problem: str, reply: str | None, *, require_scene: bool = False) -> bool:
    """Require exactly one server card with this solution. Prose proves nothing."""
    if not reply or VERIFIED_ANSWER_MARKER not in reply:
        return False
    cards = [f for f in iter_fences(reply) if f.lang == "answer"]
    if len(cards) != 1 or not cards[0].closed:
        return False
    card = cards[0]
    headers, value = answer_header_and_value(reply[card.body_start : card.body_end])
    if VERIFIED_ANSWER_MARKER not in headers:
        return False
    if not require_scene and "```simulation" not in reply:
        return verified_display(problem) == value
    # An intermediate edit can be replayed from the saved server scene. An
    # unrelated problem with the same result is insufficient evidence.
    from app.core.config import get_settings
    from app.modules.physics.fence import scene_fence
    from app.modules.physics.prompt import solve_physics_request

    outcome, block = solve_physics_request(problem, get_settings(), True)
    if outcome != "verified" or block is None or block.partial or block.display_answer != value:
        return False
    return any(
        scene_fence(f) in reply for f in block.canonical_fences if f.get("type") == "collision"
    )


def collision_reversal(problem: str) -> str | None:
    """Only the sole moving body can be implicit. Reparse the transformed source
    and require the entire same problem with just that component negated."""
    if len(problem) > 600 or not collision_text(problem):
        return None
    intent = extract_physics_intent(problem)
    if not intent or intent.physics_op != "final_velocity" or not intent.physics_params:
        return None
    params = intent.physics_params
    moving = [k for k in ("v1", "v2") if params.get(k)]
    if len(moving) != 1 or params.get("speeds"):
        return None
    key = moving[0]
    changed = reversed_sense(problem) or reversed_speed(problem)
    if not changed:
        return None
    expected = intent.model_copy(update={"physics_params": {**params, key: -params[key]}})
    if extract_physics_intent(changed) != expected or not verified_display(changed):
        return None
    return changed
