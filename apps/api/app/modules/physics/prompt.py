"""Physics-owned prompt augmentation and verified-solve boundary."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from typing import Any, Literal

from app.core.config import Settings, get_settings
from app.core.readings import kept_answer, kept_per_turn, run_with_readings
from app.modules.physics.block import _build_physics_block
from app.modules.physics.bodies import SCHOOL_GRAVITY
from app.modules.physics.chain_solve import solve_chain
from app.modules.physics.extract import extract_physics_intent, needs_physics
from app.modules.physics.isobar import pressure_reference_note
from app.modules.physics.net_force import others_share_the_force
from app.modules.physics.parts import answers_part_of, asks_count
from app.modules.physics.place_parts import solve_at_places
from app.modules.physics.reply_policy import PHYSICS_REPLY_POLICY
from app.modules.physics.scene_drawing.weight_parts import (
    asks_for_weight_parts,
    solved_weight_parts,
)
from app.modules.physics.solvers.line_scenes import SEES_MOTION
from app.modules.physics.solvers.si import params_in_si
from app.modules.physics.split_parts import solve_in_parts
from app.services.solving import VerifiedPhysicsBlock, wrap_verified_physics
from app.services.stem.latex_markup import without_markup
from app.services.stem.question_parts import PARTIAL_RESULT_NOTE
from app.services.stem.workout import PHYSICS_WORKOUT_PARTS_PROMPT, SELF_CHECK_PROMPT_RULE

logger = logging.getLogger(__name__)


def _motion_note(ops: list[str | None], question: str) -> dict[str, str] | None:
    """Applied work can be known even though other forces affect the motion."""
    if (
        ops != ["work"]
        or not SEES_MOTION.search(question)
        or not others_share_the_force(question.lower())
    ):
        return None
    return {
        "en": (
            "The work tells us how much energy this force transfers. "
            "To animate the motion, I need the net force along the path."
        ),
        "es": (
            "El trabajo indica cuánta energía transfiere esta fuerza. Para animar el movimiento "
            "necesito la fuerza neta a lo largo del recorrido."
        ),
        "fr": (
            "Le travail indique l'énergie transférée par cette force. Pour animer le mouvement, "
            "il me faut la force résultante le long du trajet."
        ),
        "pt": (
            "O trabalho indica quanta energia essa força transfere. Para animar o movimento, "
            "preciso da força resultante ao longo do percurso."
        ),
        "tr": (
            "İş, bu kuvvetin aktardığı enerjiyi gösterir. "  # noqa: RUF001 - Turkish spelling
            "Hareketi canlandırmak için yol boyunca net kuvveti bilmem gerekiyor."  # noqa: RUF001 - Turkish spelling
        ),
        "ru": (
            "Работа показывает, сколько энергии передаёт эта сила. Для анимации движения "
            "нужно знать равнодействующую всех сил вдоль траектории."
        ),
        "am": (
            "ሥራው ይህ ኃይል ምን ያህል ኢነርጂ እንደሚያስተላልፍ ያሳያል። "
            "እንቅስቃሴውን ለማሳየት በመንገዱ አቅጣጫ ያለውን ጠቅላላ ኃይል ማወቅ ያስፈልገኛል።"
        ),
        "hi": (
            "कार्य बताता है कि यह बल कितनी ऊर्जा स्थानांतरित करता है। गति का ऐनिमेशन "
            "दिखाने के लिए मुझे पथ की दिशा में लगने वाला कुल बल चाहिए।"
        ),
    }


def unverified_physics_note(question: str = "") -> str:
    instruction = (
        pressure_reference_note(question) or "Compute the result and write it under Answer. "
    )
    return (
        "Physics note: a physics request was detected, but no complete verified "
        "solver result is available. Do not claim verification or drop units. "
        "Still finish under Answer with the result and units in inline math. "
        "Never end on the Answer heading. If there is no unique result, say "
        "what is missing instead of leaving Answer blank. Do not emit answer, "
        "graph, or simulation fences.\n\n"
        f"{PHYSICS_REPLY_POLICY} {PHYSICS_WORKOUT_PARTS_PROMPT}\n\n"
        "No verified numbers were produced for this request, so the copy-verified "
        f"rule does not apply. {instruction}"
        f"{SELF_CHECK_PROMPT_RULE}"
    )


def _no_answer_note(reason: str) -> str:
    """A question that states a value no such quantity takes has no answer as written: the
    reply says why and works nothing out (``out_of_range``)."""
    return (
        f"Physics note: the question as written has no answer. {reason} Say so plainly in "
        "the reply's first line, as a fact about the question, and work out no result from "
        "it: no Given, Solution or Answer, and no ```worked block. This replaces the rule to "
        "finish under Answer. Ask which value they meant when one is likely, such as a minus "
        "sign typed by mistake. Do not emit answer, graph, or simulation fences."
    )


def _no_case_note(reason: str) -> str:
    """The law, filled with the question's values, says the case it pictures does not happen
    (``out_of_range.result_without_a_case``): that is the answer, and no card states the
    impossible value."""
    return (
        f"Physics note: {reason} Answer with that: show the law and its value if it helps, "
        "then say plainly what happens instead, as the answer. Write no ```worked block, no "
        "answer card and no ```answer fence: a negative value here is no answer."
    )


def _sign_check_note(reason: str) -> str:
    """The question's law, filled with its values as signed, gives a result no such quantity
    takes. Its signs may only mark directions, so the reply checks them before it answers."""
    return (
        f"{unverified_physics_note()}\n\nPhysics sign check: {reason} Check the signs the "
        "question states before you answer. When they make it impossible as written (a force "
        "said to point against the acceleration it gives), say so plainly and work out no "
        "result. When they only mark directions (a braking force given as a size beside a "
        "deceleration written negative), answer with sizes and say so."
    )


PhysicsOutcome = Literal["skip", "note", "failed", "symbolic", "verified", "picture"]


@dataclass(frozen=True)
class NoAnswer:
    """Why a declined question has no answer as written, as the note the prompt carries."""

    note: str
    # The question states the value itself (a -5 Ω resistor), or its result says its case
    # does not happen (a string gone slack): the reply works nothing out.
    # A result is only as signed as the reader read it, and may be answered with sizes.
    stated: bool


def solve_physics_request(
    user_content: str, settings: Settings, needs_subject: bool | None
) -> tuple[PhysicsOutcome, VerifiedPhysicsBlock | None]:
    """Read a physics request and solve it, in the SymPy pool (never on the event loop).

    ``skip``: not physics. ``note``: physics with no template, so the prompt note.
    ``failed``: a template matched and its solve failed. ``symbolic`` and ``verified``
    carry the block; ``picture`` carries a free-body diagram and no result ("draw the
    forces on a box on a 30° incline" names no mass and no μ).

    Under the app's own settings a text is solved once a turn (``_solved_once``): routing
    asked it of the line, and the turn's solve and the follow-ups asked it again, a full
    solve each time (audit, 2026-11-25).
    """
    if _as_configured(settings):
        return _solved_once(user_content, needs_subject)
    return _solve_physics_request(user_content, settings, needs_subject)


# What a turn's settings may narrow for its user (``account.settings_for_user``): the
# physics solve reads neither, so a user with web search off shares the app's solve.
_UNREAD_SWITCHES = ("web_search_enabled", "image_search_enabled")


def _as_configured(settings: Settings) -> bool:
    """``settings`` solve as the app's own do: the same, but for switches the solve never
    reads."""
    app = get_settings()
    if settings is app:
        return True
    same_switches = {name: getattr(app, name) for name in _UNREAD_SWITCHES}
    return settings.model_copy(update=same_switches) == app


@kept_per_turn
def _solved_once(
    user_content: str, needs_subject: bool | None
) -> tuple[PhysicsOutcome, VerifiedPhysicsBlock | None]:
    """``solve_physics_request`` under the app's settings, kept for the turn by its text."""
    return _solve_physics_request(user_content, get_settings(), needs_subject)


def solved_already(user_content: str, settings: Settings) -> bool:
    """Whether this turn has already solved ``user_content`` to a verified answer under
    ``settings`` (routing asks it of the line): no solve is run here."""
    if not _as_configured(settings):
        return False
    kept = kept_answer(_solved_once, user_content, True)
    return kept is not None and kept[0] == "verified"


def kept_block(user_content: str) -> VerifiedPhysicsBlock | None:
    """The block this turn's solve of ``user_content`` reached, never solved here: None when
    the turn solved none (``core.readings.kept_answer``)."""
    for needs_subject in (True, None, False):
        kept = kept_answer(_solved_once, user_content, needs_subject)
        if kept is not None:
            return kept[1]
    return None


def _solve_physics_request(
    user_content: str, settings: Settings, needs_subject: bool | None
) -> tuple[PhysicsOutcome, VerifiedPhysicsBlock | None]:
    detected = needs_physics(user_content) if needs_subject is None else needs_subject
    if not detected:
        return "skip", None
    from app.modules.physics.symbolic.request import (
        is_symbolic_physics_request,
        parse_symbolic_physics_request,
    )

    if is_symbolic_physics_request(user_content):
        request = parse_symbolic_physics_request(user_content)
        if request is None:
            return "note", None
        from app.modules.physics.symbolic.solver import build_symbolic_physics_block

        try:
            return "symbolic", build_symbolic_physics_block(request, user_content)
        except Exception:
            logger.info("symbolic physics model declined", exc_info=True)
            return "failed", None
    intent = extract_physics_intent(user_content)
    read_text = user_content
    # The parts and asks a LaTeX paste holds are its plain text's (``latex_markup``).
    user_content = without_markup(user_content)
    block: VerifiedPhysicsBlock | None = None
    if intent is not None:
        try:
            block = _build_physics_block(intent, settings, [])
        except Exception:
            logger.warning("physics solve failed for kind=%s", intent.kind, exc_info=True)
    # A question that asks more than one law answered, or that no one law answered: every
    # ask by its own law, laws chained (``chain_solve``), else each part read alone.
    if block is None or (len(block.physics_parts) < 2 and asks_count(user_content) > 1):
        block = _more_answered(block, user_content, settings)
    if block is not None and not _answers_a_meeting(block, user_content):
        block = None
    if block is None:
        return _picture_or(user_content, "note" if intent is None else "failed")
    partial = answers_part_of(user_content, block.physics_intent, len(block.physics_parts))
    from app.modules.physics.data_precision import data_figures, graded_law

    intent_op = block.physics_intent.physics_op if block.physics_intent is not None else None
    ops: list[str | None] = [part.op for part in block.physics_parts] or [intent_op]
    graded = all(graded_law(op) for op in ops)
    return "verified", replace(
        block,
        text=wrap_verified_physics(block.text),
        canonical_fences=_asked_fences(block, user_content),
        partial=partial,
        read_text=read_text,
        data_figures=data_figures(block.physics_intent, user_content, graded=graded),
        figures_graded=graded,
        diagram_note=_motion_note(ops, user_content),
    )


def _asked_fences(block: VerifiedPhysicsBlock, user_content: str) -> list[dict[str, Any]]:
    """The solve's pictures, a slope's with the weight's components the question asks to see."""
    intent = block.physics_intent
    if intent is None or not asks_for_weight_parts(user_content):
        return block.canonical_fences
    givens = params_in_si(intent)
    return solved_weight_parts(
        block.canonical_fences, givens.get("m"), givens.get("g", SCHOOL_GRAVITY["earth"])
    )


def solve_or_say_why(
    user_content: str, settings: Settings, needs_subject: bool | None
) -> tuple[PhysicsOutcome, VerifiedPhysicsBlock | None, NoAnswer | None]:
    """``solve_physics_request``, and for a question it declines, why the question has no
    answer as written when its values say so (``out_of_range``), in the same pool call."""
    outcome, block = solve_physics_request(user_content, settings, needs_subject)
    if outcome in ("verified", "note", "failed"):
        from app.modules.physics.peak_conflict import stated_peak_conflict

        # Values that contradict each other have no answer as written, whichever one a
        # solve read: the reply says so, and no card certifies one reading of them.
        conflict = stated_peak_conflict(user_content)
        if conflict is not None:
            return "failed", None, NoAnswer(_no_answer_note(conflict), stated=True)
    if outcome not in ("note", "failed"):
        return outcome, block, None
    from app.modules.physics.out_of_range import (
        result_out_of_range,
        result_without_a_case,
        stated_out_of_range,
    )

    stated = stated_out_of_range(user_content)
    if stated is not None:
        return outcome, None, NoAnswer(_no_answer_note(stated), stated=True)
    no_case = result_without_a_case(user_content, settings)
    if no_case is not None:
        return outcome, None, NoAnswer(_no_case_note(no_case), stated=True)
    result = result_out_of_range(user_content)
    if result is not None:
        return outcome, None, NoAnswer(_sign_check_note(result), stated=False)
    return outcome, None, None


def _answers_a_meeting(block: VerifiedPhysicsBlock, user_content: str) -> bool:
    """A question asking when two bodies meet is answered only by a law of their relative
    velocity, every part of it: one body's law, read alone or chained, answered the
    cruiser's catch-up as a fall (owner's phone, 2026-11-17). The rest is the formal
    reader's or the model's working. Any other question is answered as it was."""
    from app.modules.physics.catalog import formula_spec
    from app.modules.physics.catalog.kinematics import RELATIVE_VELOCITY
    from app.modules.physics.extractors.relative_motion import asks_where_two_meet

    if not asks_where_two_meet(user_content):
        return True
    intent = block.physics_intent
    ops = [part.op for part in block.physics_parts] or [(intent and intent.physics_op) or ""]
    specs = [formula_spec(op) for op in ops]
    return all(spec is not None and spec.law_name == RELATIVE_VELOCITY for spec in specs)


def _more_answered(
    block: VerifiedPhysicsBlock | None, user_content: str, settings: Settings
) -> VerifiedPhysicsBlock | None:
    """The first of the chain, the part-by-part and the place-by-place solve that answers
    more of the question than ``block``: any answer where there was none, else more parts.
    The same question answered again by another law keeps the first answer."""
    answered = 0 if block is None else max(len(block.physics_parts), 1)
    for solve in (solve_chain, solve_in_parts, solve_at_places):
        found = solve(user_content, settings)
        if found is not None and max(len(found.physics_parts), 1) > answered:
            return found
    return block


def _picture_or(
    user_content: str, outcome: PhysicsOutcome
) -> tuple[PhysicsOutcome, VerifiedPhysicsBlock | None]:
    """Nothing solved, but the forces it asks to see can still be drawn."""
    from app.modules.physics.force_drawn import force_picture_block

    block = force_picture_block(user_content)
    return ("picture", block) if block is not None else (outcome, None)


async def build_physics_augmentation(
    user_content: str,
    settings: Settings,
    *,
    needs_subject: bool | None = None,
) -> tuple[str | None, VerifiedPhysicsBlock | None, bool, bool]:
    """Build physics context without passing through math extraction or blocks.

    The third value is true only when a matching template was solved and that
    solve failed, or the question has no answer as written. A physics question with
    no template still gets the prompt note, and it is not reported as a failed check.
    The fourth is true when the question states a value no such quantity takes, or its
    result says its case does not happen (a string gone slack): the reply works nothing
    out (``SubjectAugmentation.unanswerable``).
    """
    if not settings.physics_enabled:
        return None, None, False, False
    try:
        # With the turn's readings: a text routing already solved is not solved again.
        outcome, block, no_answer = await run_with_readings(
            solve_or_say_why,
            user_content,
            settings,
            needs_subject,
            timeout=settings.stem_solve_timeout_seconds,
        )
    except TimeoutError:
        logger.warning(
            "physics read and solve timed out after %ss", settings.stem_solve_timeout_seconds
        )
        return unverified_physics_note(user_content), None, True, False
    except Exception:
        logger.warning("physics read and solve failed", exc_info=True)
        return unverified_physics_note(user_content), None, True, False
    if outcome == "skip":
        return None, None, False, False
    if no_answer is not None:
        return no_answer.note, None, True, no_answer.stated
    if outcome == "note":
        from app.modules.physics.scene_drawing.vectors import (
            displacement_direction,
            stated_displacements,
        )
        from app.modules.turn_reading.see_request import asks_for_a_drawing, asks_to_see

        if scene := stated_displacements(user_content):
            note = unverified_physics_note(user_content) + displacement_direction(
                user_content, scene
            )
            # The separate figure read may classify a bearing question as maths.
            # Carry its fully specified path beside the prompt, without certifying prose.
            clauses = re.split(r"[.?!;]|\band\b", user_content, flags=re.I)
            if any(asks_for_a_drawing(line) or asks_to_see(line) for line in clauses):
                block = VerifiedPhysicsBlock(
                    text=note,
                    subject="physics",
                    canonical_fence=scene.model_dump(),
                    allow_direct=False,
                    picture_only=True,
                )
            return note, block, False, False
        return unverified_physics_note(user_content), None, False, False
    if outcome == "picture" and block is not None:
        return block.text, block, False, False
    if block is None:
        return unverified_physics_note(user_content), None, True, False
    policy = (
        f"{PHYSICS_REPLY_POLICY}\n\n{PARTIAL_RESULT_NOTE}"
        if block.partial
        else PHYSICS_REPLY_POLICY
    )
    return f"{block.text}\n\n{policy}", block, False, False
