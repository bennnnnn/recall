"""Verified-solve primitives shared by every subject that solves and verifies
homework (math, physics, and any solver-backed subject after them).

This module deliberately holds no subject's business logic — no equation
solving, no physics formulas, no chemistry stoichiometry. It holds only the
vocabulary subjects use to hand a verified result to the chat turn: the
subjects' names, the error a solve raises when it declines, the block that
carries a verified answer (plus optional fence/trajectory data) into the system
prompt, and what a subject's solve returns (``SubjectAugmentation``).

Math and physics both import from here directly instead of one importing
through the other's package — see docs/SUBJECT_SEPARATION_TICKETS.md (S2).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from app.services.stem.workout import GIVEN

# TYPE_CHECKING only: `math.solve` imports `SolveServiceError` from this module
# (see below), so a real import of `math.solve.key_steps` here — which would
# run `math/solve/__init__.py` first, like any submodule import does — would
# cycle straight back before this module finishes defining that name. Every
# use of KeyStep below is an annotation (`from __future__ import annotations`
# makes them lazy strings), so no runtime import is needed at all.
if TYPE_CHECKING:
    from app.modules.math import KeyStep, MathResponseIntent
    from app.modules.math.schemas import (
        GeometryRequest,
        MathImageExtract,
        NewtonMethodInput,
        NewtonMethodResult,
    )
    from app.modules.physics.schemas import PhysicsIntent
    from app.modules.physics.schemas.symbolic import SymbolicPhysicsRequest

# The subjects a turn is solved by. The subject registry (``services/subjects/registry``)
# holds one adapter per name; the name is here, beside the block each subject hands back,
# because every subject's block names it and the registry imports the subjects.
SubjectName = Literal["math", "physics", "chemistry"]

# What a subject's ``option_holding`` answers when two or more options of a practice card each
# say the solve's answer as the card asks it ((x - 2)(3x - 1) and (3x - 1)(x - 2) for "the
# factored form of 3x² - 7x + 2"): the card has more than one right option and cannot stand.
SEVERAL_HOLD = -1

VERIFIED_MATH_BEGIN = "[BEGIN VERIFIED MATH]"
VERIFIED_MATH_END = "[END VERIFIED MATH]"
VERIFIED_PHYSICS_BEGIN = "[BEGIN VERIFIED PHYSICS]"
VERIFIED_PHYSICS_END = "[END VERIFIED PHYSICS]"
_VERIFIED_MARKERS = (
    VERIFIED_MATH_BEGIN,
    VERIFIED_MATH_END,
    VERIFIED_PHYSICS_BEGIN,
    VERIFIED_PHYSICS_END,
)


class SolveServiceError(ValueError):
    """A deterministic subject solve declined invalid or unsupported input."""


class ImpossibleProblemError(SolveServiceError):
    """A solve declined because the question, as the solver read it, describes something no
    real case has: a compound whose ions cannot balance, an equation no coefficients balance,
    values that give a negative mass. Its message is that reason, a sentence for the reply's
    model. Told only that nothing verified, the model gave NaCl3 a molar mass of 129 g/mol
    (live round, 2026-11-14)."""


class NoSuchCaseError(ImpossibleProblemError):
    """The law's result says the case the question pictures does not happen: a string at the
    top of a vertical circle with a negative tension has gone slack, and the body has left
    its circle. Its message says so, for the reply's model; the answer is that statement,
    never the negative value."""


@dataclass(frozen=True)
class PartReply:
    """One request and its completed server reply, if a solver could produce one."""

    question: str
    direct_text: str | None


@dataclass(frozen=True)
class VerifiedSolveBlock:
    """Subject-neutral transport for one deterministic, verified solve.

    Subject algorithms own extraction, solving, traces, and presentation.
    Chat owns only this canonical transport: prompt text, exact result fences,
    and optional subject-rendered direct output.  Subject-specific state lives
    on the subclasses below rather than turning math into physics' container.

    ``canonical_fences`` collects fences across multiple tool-loop rounds
    (e.g. a geometry fence from round 1 and a graph fence from round 2) so
    ``validate_math_fences`` can match each by type instead of only using
    the last round's fence. ``canonical_fence`` stays the primary/first for
    backward compatibility."""

    text: str
    subject: SubjectName
    canonical_fence: dict[str, Any] | None = None
    canonical_answer: str | None = None
    # Optional user-facing spelling of the same verified value. Geometry uses
    # this to retain a numeric canonical value for guards while showing the
    # correct linear/square unit in the checked answer card.
    display_answer: str | None = None
    canonical_fences: list[dict[str, Any]] = field(default_factory=list)
    # Some results need language around the canonical data; closed requests
    # may return a subject-rendered reply without asking a model to recalculate.
    allow_direct: bool = True
    direct_reply: str | None = None
    direct_request_text: str | None = None
    direct_answer_binding: str | None = None
    domain_conditions: tuple[str, ...] = ()
    excluded_values: tuple[str, ...] = ()
    # A question in parts, each part verified on its own: every part's block, in order.
    # This block (the first part's) stands for the turn; the fence check keeps each
    # part's card and pictures (``chat.finalize.finalize_subjects``).
    question_parts: tuple[VerifiedSolveBlock, ...] = ()
    # A worksheet's questions: which question of the plan each of ``question_parts`` solved.
    # Each is held to its own section of the reply (``chat.finalize.request_sections``).
    solved_questions: tuple[int, ...] = ()
    # Parts of a partial solve in the order asked. A sentinel for each unresolved part
    # keeps the solved part's card from taking its place.
    partial_replies: tuple[PartReply, ...] = ()
    # The fewest significant figures among the measured values the solver read, 0 when it
    # says none: "to the correct number of significant figures" is this many
    # (``rounding_rule.data_precision``).
    data_figures: int = 0
    # Every card answers a law graded in its data's figures (the gas laws): the card keeps
    # ``data_figures`` unasked, never the rule's two places (``physics.data_precision``).
    figures_graded: bool = False
    # A requested diagram may only be partly determined. Keep the solver's
    # explanation in the reply language even beside a picture of the known part.
    diagram_note: dict[str, str] | None = None
    # Only the picture is the server's: the question's answer is the model's own, and every
    # check of an unanswered turn still runs on it.
    picture_only: bool = False
    # The solver writes its card's numbers to the precision the subject grades, and the card
    # pass leaves them so unless the user asks another (``chat.worked.card_numbers``): chemistry's
    # significant figures of the data. False: the card is shown by the one rule.
    card_precision_own: ClassVar[bool] = False

    @property
    def cards_keep_precision(self) -> bool:
        """Every card of the turn (each part's) keeps the solver's own precision."""
        return all(block.card_precision_own for block in (self, *self.question_parts))

    @property
    def graded_figures(self) -> int:
        """The figures every checked card of the turn keeps unasked, when each part answers a
        law graded in its data's figures (the gas laws): the fewest any part's data has; 0
        when one part answers another law, or no part's data says any."""
        blocks = (self, *self.question_parts)
        if not all(block.figures_graded for block in blocks):
            return 0
        return min((block.data_figures for block in blocks if block.data_figures), default=0)


def answered_by_solver(block: VerifiedSolveBlock | None) -> bool:
    """A solver worked the question out, not only drew its picture."""
    return block is not None and not getattr(block, "picture_only", False)


@dataclass(frozen=True)
class VerifiedMathBlock(VerifiedSolveBlock):
    """Math-only verified state and deterministic teaching traces."""

    subject: Literal["math"] = "math"
    # Ordered inverse-operation (or factor / formula) trace for equation lessons.
    key_steps: tuple[KeyStep, ...] = ()
    given_latex: str | None = None
    # Which section holds the problem line: GIVEN for an equation; REQUIRED when the
    # problem line is the question itself (a derivative or an integral to evaluate).
    given_label: str = GIVEN
    check_latex: str | None = None
    alternate_method_note: str | None = None
    # The worked layout for a closed result (formula, then substitution). Unlike
    # ``direct_reply`` it is shown only after every direct-reply guard passes,
    # so "and explain why" still reaches the model.
    worked_reply: str | None = None
    # A graph-only reply's line above its graph, from SymPy's values: a parabola's vertex,
    # where the curve crosses each axis (``math.solve.graph_frame``).
    graph_caption: str | None = None
    # Paired snapshots of the actual Newton solve; never reconstruct iterations.
    newton_input: NewtonMethodInput | None = None
    newton_result: NewtonMethodResult | None = None
    # Standard derivatives/integrals additionally use the strict calculus
    # whole-request grammar; calculus applications have their own extractors
    # and therefore leave this false.
    direct_requires_calculus_guard: bool = False
    # The question asks for more than this card answers: the model answers the rest, and the
    # card lands under its own part (``math.fence``), as physics' does.
    partial: bool = False
    # Presentation is classified once for the turn, then enforced by direct
    # routing, prompt guidance, and final fence attachment. In particular,
    # ``reveal_answer=False`` is a hard policy boundary for tutoring hints.
    response_intent: MathResponseIntent | None = None
    # What the question asked, copied from the intent so presentation never
    # reads the question again. Server-side only: no reply or record holds it.
    geometry_request: GeometryRequest | None = None
    plot_point: tuple[float, float] | None = None
    # The result answers a question in words, not an equation or expression the user
    # typed: a reply working it to another value leaves it unchecked (``math.fence_conflict``).
    read_from_words: bool = False
    # The asked quantity's symbol and names ("A", "area"): the value a reply writes against
    # them is the one held to the card (``services.stem.asked_value``).
    asked: tuple[str, ...] = ()
    # The value is an indefinite integral's antiderivative, its + C the constant of
    # integration: the one card a reply's own equal form may take (``math.card_form``).
    antiderivative: bool = False
    # Its direct reply grades the student's own working (``math.tools.block.work``): the one
    # direct reply a message stating their result may take (``math.tools.direct``).
    grades_work: bool = False


@dataclass(frozen=True)
class PhysicsPartWorking:
    """One part of a physics question in parts, worked and answered on its own."""

    op: str
    symbol: str
    title: str
    formulas: tuple[str, ...]
    substitutions: tuple[str, ...]
    # Its own card: the value alone, as plain text and as LaTeX.
    answer: str
    display_answer: str
    # Its own pictures (a scene, a diagram, a graph): placed right after its card.
    pictures: tuple[dict[str, Any], ...] = ()
    # The card's values as the solve reached them, unrounded, in its units: the working
    # ends on them, and only the card rounds (``physics.working_steps``).
    answer_values: tuple[float, ...] = ()
    # Each value's unit, as the solve wrote it ("m/s"): what a second reading is held to.
    answer_units: tuple[str, ...] = ()
    comparison_values: tuple[float, ...] = ()


@dataclass(frozen=True)
class VerifiedPhysicsBlock(VerifiedSolveBlock):
    """Physics-only verified state used by physics presentation guards."""

    subject: Literal["physics"] = "physics"
    physics_intent: PhysicsIntent | None = None
    physics_working: str | None = None
    physics_formulas: tuple[str, ...] = ()
    physics_substitutions: tuple[str, ...] = ()
    # A question in parts: each part's working and card, in the order asked.
    physics_parts: tuple[PhysicsPartWorking, ...] = ()
    # The card's values as the solve reached them, unrounded, in its units (``PhysicsPartWorking``).
    answer_values: tuple[float, ...] = ()
    answer_units: tuple[str, ...] = ()
    # The independent check compares the signed components, including values a card
    # presents as magnitudes with directions.
    comparison_values: tuple[float, ...] = ()
    symbolic_request: SymbolicPhysicsRequest | None = None
    # The question asks for more than this result answers: the model answers the rest.
    partial: bool = False
    # The words physics read this result from. A typed reading of the student's own words
    # keeps its card over a model's other value; a follow-up's rewrite or a photo's reading
    # does not (``physics.fence``).
    read_text: str | None = None


@dataclass(frozen=True)
class SubjectAugmentation:
    """What a subject's solve hands the turn (``services/subjects/registry``)."""

    subject: SubjectName | None
    prompt_block: str | None
    verified: VerifiedSolveBlock | None
    unverified: bool = False
    # Both halves of "…, and also …", or each question of a problem in parts, already
    # rendered. Chat shows this and does not ask the model to redo any of them.
    direct_text: str | None = None
    # The question as written has no answer (a -5 Ω resistor, NaCl3): the prompt block says
    # why, and the reply works nothing out, so the turn gets no ```worked block either.
    unanswerable: bool = False


@dataclass(frozen=True)
class PhotoReading:
    """What a subject read off a turn's photo (``SubjectPhoto.read``)."""

    # Maths' structured read, when it found an equation to solve.
    extract: MathImageExtract | None
    # The message with the line the prompt states the photo's problem in.
    content: str
    # The reader was not sure what it read: the turn still solves and answers it, and
    # nothing from it is certified (no check on its card).
    uncertain: bool = False
    # The photo's words as the reader transcribed them, for the subject order to read when
    # the reader did not state them itself (maths' reading of a physics word problem).
    transcription: str | None = None


def wrap_verified_math(text: str) -> str:
    body = text.strip()
    if VERIFIED_MATH_BEGIN in body or VERIFIED_PHYSICS_BEGIN in body:
        return body
    return f"{VERIFIED_MATH_BEGIN}\n{body}\n{VERIFIED_MATH_END}"


def wrap_verified_physics(text: str) -> str:
    body = text.strip()
    if VERIFIED_PHYSICS_BEGIN in body or VERIFIED_MATH_BEGIN in body:
        return body
    return f"{VERIFIED_PHYSICS_BEGIN}\n{body}\n{VERIFIED_PHYSICS_END}"


def strip_verified_solve_markers(text: str) -> str:
    """Remove the verified-math sentinels if a model echoed them into its reply.

    ``wrap_verified_math`` puts these around the block injected into the
    prompt. They are scaffolding: the model is told never to mention a system
    block, but instruction is not enforcement, and the same class of leak has
    already reached a user once (the SymPy note under an anatomy answer).

    The text *between* the markers is kept. A model that echoed the block
    usually put the real answer inside it, and an empty reply is worse than a
    slightly formal one — stripping the scaffolding is enough to make it read
    as prose. Blank runs left behind are collapsed so removing a marker that
    sat on its own line does not leave a gap.
    """
    if not any(marker in text for marker in _VERIFIED_MARKERS):
        return text
    stripped = text
    for marker in _VERIFIED_MARKERS:
        stripped = stripped.replace(marker, "")
    return re.sub(r"\n{3,}", "\n\n", stripped).strip()
