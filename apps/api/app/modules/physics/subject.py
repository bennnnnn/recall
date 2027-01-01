"""Physics as the subject registry asks it (``services/subjects/registry``).

The adapter calls what physics already has: the verified block through ``prompt``, the
direct reply through ``direct``, and its prompt copy from ``reply_policy`` and ``followup``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

from app.core.readings import kept_reading
from app.modules.physics.cross_check import (
    cross_check,
    cross_check_on,
    drop_reading,
    start_reading,
)
from app.modules.physics.extract import needs_physics
from app.modules.physics.field_lines.contract import FIELD_DRAW_CONTRACT
from app.modules.physics.followup import (
    PHYSICS_FOLLOWUP_HINT,
    physics_followup_problem,
    physics_followup_whole,
    shown_physics_problem,
)
from app.modules.physics.followup import motion_change_options as motion_change_options
from app.modules.physics.prompt import (
    build_physics_augmentation,
    kept_block,
    solved_already,
    unverified_physics_note,
)
from app.modules.physics.reply_policy import (
    PHYSICS_REPLY_POLICY,
    PHYSICS_VECTORS,
    physics_prompt_hints,
)
from app.modules.physics.scene_drawing.contract import (
    DESCRIBED_PICTURE_SPEECH,
    MOTION_DRAW_CONTRACT,
    SCENE_DRAW_CONTRACT,
    VECTORS_DRAW_CONTRACT,
)
from app.modules.physics.scene_drawing.values import states_quantities
from app.modules.turn_reading.see_request import asks_to_see
from app.services.solving import PhotoReading, SubjectAugmentation, VerifiedPhysicsBlock
from app.services.stem.graph_facts import GraphFactReader, GraphFacts
from app.services.subject_hints import SubjectHints
from app.services.text.fence_langs import SOLVED_PICTURE_LANGS

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.services.formal.answer import FormalAnswer
    from app.services.solving import VerifiedSolveBlock
    from app.services.stem.rounding_rule import Precision
    from app.services.subjects.registry import SubjectRequest


def _physics_request_text(user_content: str) -> str:
    """The problem a physics turn verifies.

    A scanned photo's caption is a protocol line. When the turn read the photo, that
    reading is the problem, whichever tab took it (a physics word problem on the maths
    tab); without one, the caption alone gets the unverified physics note.
    """
    from app.services.subject_scan import confirmed_scan_reading, scanner_camera_subject

    if scanner_camera_subject(user_content) is None:
        return user_content
    return confirmed_scan_reading(user_content) or user_content


def _measurement_note(text: str) -> str | None:
    if not (6 <= len(text) <= 4000) or text.count(",") + text.count(";") < 4:
        return None
    from app.modules.physics.scene_drawing.quantity_roles import measurement_note

    return measurement_note(text)


_HINTS = SubjectHints(
    physics_prompt_hints,
    (PHYSICS_REPLY_POLICY,),
    shared_math_ink=False,
    followup=(PHYSICS_FOLLOWUP_HINT,),
    # Only where no solver checked the turn: a verified impulse is copied as its solver wrote it.
    worked=(PHYSICS_VECTORS,),
    measurement_note=_measurement_note,
    # Its words are rules the leak pass knows: the contract a field picture is described by.
    beside_visuals=(
        FIELD_DRAW_CONTRACT,
        SCENE_DRAW_CONTRACT,
        VECTORS_DRAW_CONTRACT,
        MOTION_DRAW_CONTRACT,
        DESCRIBED_PICTURE_SPEECH,
    ),
)


def _read_quantities(problem: str | None) -> str | None:
    """A follow-up's problem, its quantities read as it is resolved, in the pool: the setup
    contract asks the kept reading of the problem on the loop (``PhysicsFigure.contract_for``),
    and "What if the masses were 4 kg and 6 kg?" was never read there."""
    if problem is not None:
        states_quantities(problem)
    return problem


@dataclass(frozen=True)
class PhysicsFollowups:
    def changed_problem(
        self, problem: str, changes: Sequence[tuple[str | None, str]]
    ) -> str | None:
        from app.modules.physics.followup import changed_physics_problem

        return _read_quantities(changed_physics_problem(problem, changes))

    def restates(self, problem: str, line: str) -> bool:
        from app.modules.physics.followup import restates_physics_problem

        return restates_physics_problem(problem, line)

    def states_new(self, problem: str, line: str) -> bool:
        from app.modules.physics.followup import physics_states_new

        return physics_states_new(problem, line)

    def takes_every_change(
        self, problem: str, rewritten: str, line: str, new: Sequence[str]
    ) -> bool:
        from app.modules.physics.followup import physics_change_whole

        return physics_change_whole(problem, rewritten, line, new)

    def problem(
        self,
        query: str | None,
        recent: Sequence[Any],
        *,
        blocked: Callable[[str], bool] | None = None,
    ) -> str | None:
        return _read_quantities(physics_followup_problem(query, recent))

    def continues(
        self,
        query: str | None,
        recent: Sequence[Any],
        *,
        blocked: Callable[[str], bool] | None = None,
    ) -> bool:
        return physics_followup_problem(query, recent) is not None

    def previous_result(self, reply: str) -> str | None:
        return None

    def continues_alone(self, line: str) -> bool:
        return False

    def borrows_earlier(self, line: str) -> bool:
        return False

    def asks_to_see(self, line: str, recent: Sequence[Any] | None = None) -> bool:
        return asks_to_see(line) and (recent is None or any(recent))

    def shown_problem(
        self, line: str, recent: Sequence[Any], referent: str | None = None, *, asked: bool = False
    ) -> str | None:
        # "Draw it": the problem it shows is read for its quantities here, in the pool, as a
        # changed one is, so the setup contract finds the reading kept (Gemini, PR #2490).
        return _read_quantities(shown_physics_problem(line, referent, asked=asked, recent=recent))


@dataclass(frozen=True)
class PhysicsFence:
    """Physics checks the replies it verified (chat's finalize passes)."""

    def owns(self, verified: VerifiedSolveBlock | None) -> bool:
        return isinstance(verified, VerifiedPhysicsBlock)

    def needs_check(self, text: str, verified: VerifiedSolveBlock | None) -> bool:
        return True

    def samples(self, text: str, verified: VerifiedSolveBlock | None) -> bool:
        return False  # its check samples nothing

    def check(
        self, text: str, verified: VerifiedSolveBlock | None, correct: bool, user_text: str
    ) -> str:
        from app.modules.physics.fence import validate_physics_fences

        return validate_physics_fences(
            text, verified=_physics_block(verified), correct=correct, user_text=user_text
        )

    def recover(self, text: str, verified: VerifiedSolveBlock | None) -> str:
        from app.modules.physics.fence import replace_unclosed_physics_fences_safe

        return replace_unclosed_physics_fences_safe(text, _physics_block(verified))

    def cards(self, verified: VerifiedSolveBlock) -> tuple[str, ...]:
        from app.modules.physics.fence import solver_cards

        block = _physics_block(verified)
        return solver_cards(block) if block is not None else ()

    def drop_unverified_note(self, text: str) -> str:
        # An unverified physics turn's note is in its prompt, not under the reply.
        return text

    def draws(self, text: str, settings: Settings) -> bool:
        return False

    async def named(self, text: str, settings: Settings) -> dict[str, str]:
        return {}

    def draw(self, text: str, settings: Settings, named: Mapping[str, str] | None = None) -> str:
        return text

    def tidy(self, text: str, user_text: str, verified: VerifiedSolveBlock | None) -> str:
        # A picture drawn in characters on a physics turn: the physics pack forbids it, and
        # the phone shows it as broken rows of symbols, picture or none.
        from app.modules.physics.sketches import asks_for_text_art, without_sketches
        from app.modules.turn_reading.turn import current_turn_reading

        # One the user asked for ("as ASCII art"), with no picture of the server's in its
        # place, is theirs (``reply_policy.PHYSICS_NO_SKETCH``; review of #2603).
        if asks_for_text_art(user_text) and not holds_a_picture(text):
            return text
        kept = current_turn_reading()
        physics = (
            isinstance(verified, VerifiedPhysicsBlock)
            or (kept is not None and kept.text == user_text and kept.subject == "physics")
            or _read_as_physics()
        )
        return without_sketches(text) if physics else text

    def card_precision(
        self, question: str, value: float, places: int, unit: str
    ) -> Precision | None:
        from app.modules.physics.data_precision import own_card_precision

        # The one rule, but for a gas law's card: its data's figures (owner, 2026-12-03). A
        # turn the server solved follows its solve: graded only when every part is a gas law.
        solved = kept_block(question)
        if (solved is not None and not solved.figures_graded) or "°" in unit:
            return None  # a Celsius reading moved by a change keeps its places, as in chemistry
        return own_card_precision(question)

    def option_holding(
        self, verified: VerifiedSolveBlock, question: str, options: Sequence[str]
    ) -> int | None:
        return None  # a physics answer is a value, compared as one (``chat.quiz_values``)

    def option_workings(
        self, verified: VerifiedSolveBlock, question: str, options: Sequence[str]
    ) -> tuple[str | None, ...]:
        return ()  # a value: what it works out to is the value itself


def _read_as_physics() -> bool:
    """The turn's read, settled, calls the message physics (a phase diagram the subject
    readers read as no subject's), asked of the one accessor ``core.readings`` keeps."""
    from app.core.readings import kept_read_subject

    return kept_read_subject() == "physics"


def _physics_block(verified: VerifiedSolveBlock | None) -> VerifiedPhysicsBlock | None:
    return verified if isinstance(verified, VerifiedPhysicsBlock) else None


@dataclass(frozen=True)
class PhysicsPhoto:
    """The problem on a physics scanner photo, read in the turn and stated as its confirmed line.

    The turn then solves it as a typed physics question; a read that finds nothing leaves the
    turn an ordinary photo turn.
    """

    async def read(
        self,
        content: str,
        *,
        image_attachments: list[tuple[str, str]],
        load_image: Callable[[str], Awaitable[tuple[str, bytes] | None]],
        settings: Settings,
        on_status: Callable[[str], Awaitable[None]] | None,
    ) -> PhotoReading:
        # Its reader has no certainty signal: a plain-text vision read, stated as the line.
        if not settings.physics_enabled:
            return PhotoReading(None, content)
        from app.modules.physics.read import read_physics_problem
        from app.services.subject_scan import read_scanned_problem

        async def read(content_type: str, data: bytes) -> str:
            return await read_physics_problem(settings, content_type=content_type, data=data)

        return PhotoReading(
            None,
            await read_scanned_problem(
                content,
                subject="physics",
                image_attachments=image_attachments,
                load_image=load_image,
                read=read,
                on_status=on_status,
            ),
        )


@dataclass(frozen=True)
class PhysicsFormal:
    """A physics question its solvers did not read: a model writes it down as maths and the
    server solves it (``physics.formal_read``): each part whose setup answer agrees with the
    server's, and the relations its values break; None with neither."""

    async def answer(
        self, question: str, settings: Settings, *, model_alias: str | None = None
    ) -> FormalAnswer | None:
        from app.modules.physics import formal_read

        return await formal_read.formal_answer(question, settings, model_alias=model_alias)

    async def second(
        self, question: str, settings: Settings, *, model_alias: str, wait: float
    ) -> FormalAnswer | None:
        from app.modules.physics import formal_read
        from app.services.formal.second import second_answer

        return await second_answer(
            formal_read.formal_answer, question, settings, model_alias=model_alias, wait=wait
        )


def _read_graph_facts(text: str) -> GraphFacts:
    """Physics' reading of a question's words for maths' plot: its motion's v(t) and s(t)
    (``physics.graph_facts``). Picklable: maths runs it in the SymPy pool."""
    from app.modules.physics.graph_facts import read_graph_facts

    return read_graph_facts(text)


def holds_a_picture(text: str) -> bool:
    """The reply holds one of the server's pictures."""
    return bool(_picture_kinds(text))


# The kinds a physics figure draws: a scene (or diagram), and a motion's graph.
_SCENE_AND_GRAPH = frozenset({"simulation", "graph"})


def _picture_kinds(text: str) -> set[str]:
    """The kinds of the server's pictures ``text`` holds: "simulation", "graph", "geometry"."""
    from app.services.text.md_fence_scan import iter_fences

    return {
        fence.lang
        for fence in iter_fences(text)
        if fence.closed and fence.lang in SOLVED_PICTURE_LANGS
    }


def self_enabled(settings: Settings) -> bool:
    return bool(settings.physics_enabled)


@dataclass(frozen=True)
class PhysicsFigure:
    """Physics' pictures: the one a question is taught from, read beside the reply
    (``draw``), and the ones a reply describes (an electric field's lines, a setup's scene).

    A solve that drew its picture (a scene, a circuit, rays, a wave) holds it (``shown``),
    and a reply gets no second picture of a kind it already holds (``adds_to``): a solve's
    scene still gets the motion graphs asked for, and a reply that holds a scene and a graph
    gets nothing more (``whole``). Any
    other physics question gets the picture the figure read names and the server checks
    (``scene_drawing.figure_read``), asked for or not, under the reply; the model's own
    sketch of it then goes (``without_substitutes``). On a physics message that asks to see
    a diagram, the reply may describe it in a ```draw block too (``contract``), which the
    server checks the same way (``described``).
    """

    async def draw(
        self, question: str, earlier: Sequence[str], settings: Settings, *, asked: bool = True
    ) -> str | None:
        from app.modules.physics.scene_drawing.figure_read import draw_physics_figure

        if not self_enabled(settings):
            return None
        return await draw_physics_figure(question, earlier, settings, asked=asked)

    async def changed_figure(self, line: str, prior: str, settings: Settings) -> str | None:
        from app.modules.physics.fence import scene_fence
        from app.modules.physics.scene_drawing.figure_read import changed_network

        if not self_enabled(settings) or not settings.figure_read_enabled:
            return None
        spec = await changed_network(line, prior, settings)
        return scene_fence(spec.model_dump(mode="json", exclude_none=True)) if spec else None

    def shown(self, verified: VerifiedSolveBlock | None) -> bool:
        # A solve that drew its picture holds it, which no read adds to; a solve that drew
        # none (a work done, a moment) leaves the read's picture to be drawn.
        # Every solve carries its answer card, which is no picture (review of #2603): only a
        # card the server draws a picture in counts.
        if not isinstance(verified, VerifiedPhysicsBlock):
            return verified is not None
        return any(holds_a_picture(card) for card in PhysicsFence().cards(verified))

    def whole(self, text: str) -> bool:
        # A scene and a graph: the figure draws no other kind (a solve's scene alone leaves
        # room for the motion's graphs it was asked for).
        return _SCENE_AND_GRAPH <= _picture_kinds(text)

    def adds_to(self, text: str, fence: str) -> bool:
        # A picture of a kind the reply does not show: a slope's graphs beside its scene.
        kinds = _picture_kinds(fence)
        return bool(kinds) and not kinds & _picture_kinds(text)

    def without_substitutes(self, text: str, fence: str, user_text: str = "") -> str:
        from app.modules.physics.sketches import without_model_drawings

        return without_model_drawings(text, user_text)

    def contract_for(self, question: str, asked: bool, *, graph: bool = False) -> str:
        """A field's picture and a motion's graphs only when the message asks to see one; a
        problem's setup when
        it asks, or when it states quantities the physics readers read ("what is inertia?"
        gets neither). The quantities are the pool's reading of the turn's message, kept
        for the turn (``reads``): never read here, on the event loop, and none for a text the
        pool did not read (a photo with no words)."""
        if graph:  # a motion's graphs; a scene or a field would be drawn in their place
            return "\n".join((MOTION_DRAW_CONTRACT, DESCRIBED_PICTURE_SPEECH))
        parts = []
        if asked or kept_reading(states_quantities, question):
            parts.append(SCENE_DRAW_CONTRACT)
        if asked:
            parts += [VECTORS_DRAW_CONTRACT, FIELD_DRAW_CONTRACT, MOTION_DRAW_CONTRACT]
        if parts:
            parts.append(DESCRIBED_PICTURE_SPEECH)
        return "\n".join(parts)

    async def described(
        self,
        descriptions: Sequence[str],
        texts: Sequence[str],
        reply: str,
        settings: Settings,
        facts: GraphFactReader | None = None,
        problem: str | None = None,
        asked: bool = True,
    ) -> list[str]:
        from app.core import sympy_executor
        from app.modules.physics.scene_drawing.build import physics_fences

        return await sympy_executor.run_sympy(
            physics_fences,
            list(descriptions),
            list(texts),
            problem,
            asked,
            timeout=settings.stem_solve_timeout_seconds,
        )

    def without_drawn_substitutes(self, text: str, user_text: str = "") -> str:
        from app.modules.physics.sketches import without_model_drawings

        return without_model_drawings(text, user_text)


@dataclass(frozen=True)
class PhysicsSubject:
    name: Literal["physics"] = "physics"
    hints: SubjectHints = _HINTS
    status_phase: str = "physics"
    followups: PhysicsFollowups = PhysicsFollowups()
    fence: PhysicsFence = PhysicsFence()
    photo: PhysicsPhoto = PhysicsPhoto()
    # No model tool of its own.
    tool: None = None
    # A solve's picture (a scene, a circuit) is its own; any other physics question gets the
    # one its figure read names, checked by the server (``scene_drawing.figure_read``); a reply
    # describes a field's lines, which the server traces (``field_lines``).
    figure: PhysicsFigure = PhysicsFigure()
    # A question its solvers did not read, written down as maths by a model and solved.
    formal: PhysicsFormal = PhysicsFormal()
    graph_facts: GraphFactReader | None = _read_graph_facts

    def enabled(self, settings: Settings) -> bool:
        return settings.physics_enabled

    def asks(self, text: str, *, has_image_attachment: bool = False) -> bool:
        return needs_physics(text)

    def reads(self, text: str) -> bool:
        from app.modules.physics.extract import extract_physics_intent

        # Read here, in the pool with the turn's message, for the figure's contract
        # (``PhysicsFigure.contract_for``), which asks it on the loop.
        states_quantities(text)
        return extract_physics_intent(text) is not None

    def asks_of(self, setup: str, question: str) -> bool:
        from app.modules.physics.extract import extract_physics_intent

        intent = extract_physics_intent(f"{setup} {question}")
        return intent is not None and bool(intent.asked)

    def fast_lane(self, text: str, *, tools_on: bool, claimed: bool = True) -> bool | None:
        # Its cues read a line whether or not the order gave it physics: "a pendulum's
        # period" with no numbers still wants the strong model.
        from app.modules.physics.lane import physics_fast_lane

        return physics_fast_lane(text, tools_on=tools_on, claimed=claimed)

    def instant_reply(self, text: str, *, prior_reply: str | None) -> str | None:
        return None

    def warm(self) -> None:
        return None

    def solve_timeouts(self) -> AbstractContextManager[list[str]]:
        return nullcontext([])

    async def solve(self, request: SubjectRequest, settings: Settings) -> SubjectAugmentation:
        text = _physics_request_text(request.text)
        checks = cross_check_on(settings)
        # A line the turn already solved to a checked answer (routing asked it) gets its
        # cross-check's reading started now, beside the solve, not after it.
        early = start_reading(text, settings) if checks and solved_already(text, settings) else None
        try:
            block, physics_verified, solve_failed, unanswerable = await build_physics_augmentation(
                text,
                settings,
                needs_subject=True,
            )
            if isinstance(physics_verified, VerifiedPhysicsBlock) and checks:
                # A second reading that differs: the model answers, unchecked (``cross_check``).
                verdict = await cross_check(physics_verified, text, settings, under_way=early)
                if verdict == "disagree":
                    from app.modules.physics.solvers.suvat import motion_condition

                    condition = motion_condition(physics_verified.physics_intent)
                    block, physics_verified = unverified_physics_note(), None
                    if condition:
                        block += f"\nCheck this interpretation against the question. {condition}"
        finally:
            drop_reading(early)
        return SubjectAugmentation(
            subject="physics",
            prompt_block=block,
            verified=physics_verified,
            # No matching template is not a failed check. The prompt note still
            # tells the model not to claim a check. The reply does not say it
            # could not be verified.
            unverified=solve_failed,
            unanswerable=unanswerable,
        )

    def direct_reply(
        self,
        verified: VerifiedSolveBlock,
        user_text: str,
        *,
        has_image_attachment: bool,
        verified_request_text: str | None,
    ) -> str | None:
        if not isinstance(verified, VerifiedPhysicsBlock):
            return None
        if asks_to_see(user_text):
            from app.modules.physics.fence import scene_reply

            return scene_reply(verified, user_text)
        from app.modules.physics.direct import maybe_direct_physics_reply

        return maybe_direct_physics_reply(
            verified,
            solved_text(user_text, verified_request_text),
            has_image_attachment=has_image_attachment,
        )

    def answers_part(
        self, verified: VerifiedSolveBlock, asked: int
    ) -> tuple[VerifiedSolveBlock, str] | None:
        from app.modules.physics.parts import answers_count
        from app.services.stem.question_parts import PARTIAL_RESULT_NOTE

        if not isinstance(verified, VerifiedPhysicsBlock) or verified.partial:
            return None
        intent = verified.physics_intent
        answered = max(len(verified.physics_parts), answers_count(intent) if intent else 1)
        if asked <= answered:
            return None
        return replace(verified, partial=True), PARTIAL_RESULT_NOTE


def solved_text(user_text: str, followup_problem: str | None) -> str:
    """The text the verified result answers: the problem a follow-up rewrote ("what if the
    voltage doubled?" is "a resistance of 6 Ω and a voltage of 24 V, find the current"),
    when that problem is all the line asks; else the line, which the model answers with
    the verified result. "why?" wants the working explained, "and after 10 s, in km/h?"
    a unit the rewrite does not carry."""
    if followup_problem is None or not physics_followup_whole(user_text):
        return user_text
    return followup_problem


PHYSICS_SUBJECT = PhysicsSubject()
