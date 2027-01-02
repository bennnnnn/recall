"""Chemistry as the subject registry asks it (``services/subjects/registry``).

The adapter calls what chemistry already has: the reading of a line through ``reading``, the
verified block through ``context`` (with its fence hint from ``reply_policy``) and the direct
reply through ``direct``, each imported when it runs; and its prompt copy from
``reply_policy`` and ``followup``.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from app.modules.chemistry.followup import CHEMISTRY_FOLLOWUP_HINT, chemistry_followup_problem

# What the subject order (services/subjects/order) asks chemistry of a line.
from app.modules.chemistry.order_cues import chemistry_marked as chemistry_marked
from app.modules.chemistry.order_cues import chemistry_shaped as chemistry_shaped
from app.modules.chemistry.order_cues import closed_calculation as closed_calculation
from app.modules.chemistry.reply_policy import (
    CHEMISTRY_FENCE_HINT,
    CHEMISTRY_PRESENTATION_HINT,
    chemistry_prompt_hints,
)
from app.modules.chemistry.request import is_chemistry_question as is_chemistry_question
from app.modules.chemistry.shape_followup import (
    could_ask_a_shape,
    is_show_line,
    last_question_line,
    shape_followup_problem,
)
from app.services.solving import PhotoReading, SubjectAugmentation
from app.services.stem.graph_facts import GraphFactReader
from app.services.subject_hints import SubjectHints

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.services.solving import VerifiedSolveBlock
    from app.services.stem.rounding_rule import Precision
    from app.services.subjects.registry import SubjectRequest


_HINTS = SubjectHints(
    chemistry_prompt_hints,
    followup=(CHEMISTRY_FOLLOWUP_HINT,),
    beside_visuals=(CHEMISTRY_PRESENTATION_HINT, CHEMISTRY_FENCE_HINT),
)


@dataclass(frozen=True)
class ChemistryFollowups:
    def changed_problem(
        self, problem: str, changes: Sequence[tuple[str | None, str]]
    ) -> str | None:
        from app.modules.chemistry.followup import changed_chemistry_problem

        return changed_chemistry_problem(problem, changes)

    # Chemistry reads no asked quantity a new question could be told apart by, so a long
    # line it claims is never read as a change (``chat.decision.posed_read``).
    def restates(self, problem: str, line: str) -> bool:
        return False

    def states_new(self, problem: str, line: str) -> bool:
        from app.modules.chemistry.followup import chemistry_states_new

        return chemistry_states_new(problem, line)

    def takes_every_change(
        self, problem: str, rewritten: str, line: str, new: Sequence[str]
    ) -> bool:
        from app.modules.chemistry.followup import chemistry_change_whole

        return chemistry_change_whole(problem, rewritten, line, new)

    def problem(
        self,
        query: str | None,
        recent: Sequence[Any],
        *,
        blocked: Callable[[str], bool] | None = None,
    ) -> str | None:
        return chemistry_followup_problem(query, recent)

    def continues(
        self,
        query: str | None,
        recent: Sequence[Any],
        *,
        blocked: Callable[[str], bool] | None = None,
    ) -> bool:
        return chemistry_followup_problem(query, recent) is not None

    def previous_result(self, reply: str) -> str | None:
        return None

    def continues_alone(self, line: str) -> bool:
        return False

    def borrows_earlier(self, line: str) -> bool:
        return False

    def asks_to_see(self, line: str, recent: Sequence[Any] | None = None) -> bool:
        # "can u show me both" right after a shape answer asks for its molecules.
        if not is_show_line(line):
            return False
        return recent is None or could_ask_a_shape(last_question_line(recent))

    def shown_problem(
        self, line: str, recent: Sequence[Any], referent: str | None = None, *, asked: bool = False
    ) -> str | None:
        if asked and referent:
            # Re-solve the selected user's problem, never replay the assistant's JSON.
            # An intervening turn or a new quantity could make the original scene stale.
            from app.modules.chemistry.extract import extract_chemistry_intent
            from app.modules.chemistry.given_units import CHEMISTRY_UNITS
            from app.modules.chemistry.species_words import substance_mentions
            from app.services.law_binding.givens import scan_givens
            from app.services.stem.problem_followup import changes_relatively, message_role_content
            from app.services.stem.scaled_followup import names_a_scale
            from app.services.text.md_fence_scan import iter_fences

            if len(recent) < 2 or message_role_content(recent[-2]) != ("user", referent):
                return None
            role, reply = message_role_content(recent[-1])
            if role != "assistant" or not reply:
                return None
            if not any(f.closed and f.lang == "chem_scene" for f in iter_fences(reply)):
                return None
            # "Twice the acid volume", "with 0.300 M HCl" is another problem than the one shown.
            if (
                extract_chemistry_intent(line) is not None
                or changes_relatively(_ONCE_MORE.sub("", line))
                or names_a_scale(line)
                or any(given.unit for given in scan_givens(line, CHEMISTRY_UNITS))
            ):
                return None
            prior, current = substance_mentions(referent), substance_mentions(line)
            if prior is None or current is None:
                return None
            original = {mention.formula for mention in prior}
            if any(mention.formula not in original for mention in current):
                return None
            return referent if extract_chemistry_intent(referent) is not None else None
        return shape_followup_problem(line, recent)


# "Animate it once more" changes nothing; "with more acid" does.
_ONCE_MORE = re.compile(r"\bonce\s+more\b|\bone\s+more\s+time\b", re.IGNORECASE)


@dataclass(frozen=True)
class ChemistryFence:
    """Chemistry checks the replies it verified, and draws its molecules (chat's finalize)."""

    def owns(self, verified: VerifiedSolveBlock | None) -> bool:
        return verified is not None and verified.subject == "chemistry"

    def needs_check(self, text: str, verified: VerifiedSolveBlock | None) -> bool:
        return True

    def samples(self, text: str, verified: VerifiedSolveBlock | None) -> bool:
        return False  # its check samples nothing

    def check(
        self, text: str, verified: VerifiedSolveBlock | None, correct: bool, user_text: str
    ) -> str:
        from app.modules.chemistry.fence import validate_chemistry_fences

        return validate_chemistry_fences(text, verified=verified, correct=correct)

    def recover(self, text: str, verified: VerifiedSolveBlock | None) -> str:
        from app.modules.chemistry.fence import replace_unclosed_chemistry_fences_safe

        return replace_unclosed_chemistry_fences_safe(text, verified)

    def cards(self, verified: VerifiedSolveBlock) -> tuple[str, ...]:
        from app.modules.chemistry.fence import solver_cards

        return solver_cards(verified)

    def drop_unverified_note(self, text: str) -> str:
        from app.modules.chemistry.context import drop_unverified_chemistry_note

        return drop_unverified_chemistry_note(text)

    def draws(self, text: str, settings: Settings) -> bool:
        lowered = text.lower()
        return settings.chemistry_enabled and ("```smiles" in lowered or "```chemistry" in lowered)

    async def named(self, text: str, settings: Settings) -> dict[str, str]:
        from app.modules.chemistry.caption_lookup import checked_names

        return await checked_names(text, settings)

    def draw(self, text: str, settings: Settings, named: Mapping[str, str] | None = None) -> str:
        from app.modules.chemistry.fence import enrich_chemistry_fences_worker

        return enrich_chemistry_fences_worker(text, named)

    def tidy(self, text: str, user_text: str, verified: VerifiedSolveBlock | None) -> str:
        return text

    def card_precision(
        self, question: str, value: float, places: int, unit: str
    ) -> Precision | None:
        from app.modules.chemistry.card_figures import card_precision

        return card_precision(question, value, places, unit)

    def option_holding(
        self, verified: VerifiedSolveBlock, question: str, options: Sequence[str]
    ) -> int | None:
        from app.modules.chemistry.card_options import option_holding

        return option_holding(verified, question, options)

    def option_workings(
        self, verified: VerifiedSolveBlock, question: str, options: Sequence[str]
    ) -> tuple[str | None, ...]:
        return ()  # a value or a balance's coefficients: nothing more to work out


@dataclass(frozen=True)
class ChemistryPhoto:
    """The problem on a chemistry scanner photo, read in the turn and stated as its confirmed line.

    The turn then solves it as a typed chemistry question; a read that finds nothing leaves the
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
        if not settings.chemistry_enabled:
            return PhotoReading(None, content)
        from app.modules.chemistry.read import read_chemistry_problem
        from app.services.subject_scan import read_scanned_problem

        async def read(content_type: str, data: bytes) -> str:
            return await read_chemistry_problem(settings, content_type=content_type, data=data)

        return PhotoReading(
            None,
            await read_scanned_problem(
                content,
                subject="chemistry",
                image_attachments=image_attachments,
                load_image=load_image,
                read=read,
                on_status=on_status,
            ),
        )


@dataclass(frozen=True)
class ChemistryFigure:
    """The structure that helps teach a question about one compound, and the one a message
    asks to see that no solve drew ("can u show me a picture" after a question about it):
    ``chemistry.figure``."""

    async def draw(
        self, question: str, earlier: Sequence[str], settings: Settings, *, asked: bool = True
    ) -> str | None:
        from app.modules.chemistry.figure import draw_structure

        return await draw_structure(question, earlier, settings, asked=asked)

    def shown(self, verified: VerifiedSolveBlock | None) -> bool:
        from app.modules.chemistry.figure import solve_drew_a_structure

        return solve_drew_a_structure(verified)

    def whole(self, text: str) -> bool:
        from app.modules.chemistry.figure import holds_a_structure

        return holds_a_structure(text)

    def adds_to(self, text: str, fence: str) -> bool:
        return not self.whole(text)

    def without_substitutes(self, text: str, fence: str, user_text: str = "") -> str:
        return text

    # A reply describes no chemistry picture (``math/drawing`` is maths' alone): chat asks
    # only maths' figure for these, and chemistry's answer is none.
    def contract_for(self, question: str, asked: bool, *, graph: bool = False) -> str:
        return ""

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
        return []

    def without_drawn_substitutes(self, text: str, user_text: str = "") -> str:
        return text


@dataclass(frozen=True)
class ChemistrySubject:
    name: Literal["chemistry"] = "chemistry"
    hints: SubjectHints = _HINTS
    status_phase: str = "chemistry"
    followups: ChemistryFollowups = ChemistryFollowups()
    fence: ChemistryFence = ChemistryFence()
    photo: ChemistryPhoto = ChemistryPhoto()
    # No model tool of its own.
    tool: None = None
    # A scene or an asked-for molecule comes with its solve; the structure of the one compound
    # a question is about, unasked, from a read beside the reply (``chemistry.figure``).
    figure: ChemistryFigure = ChemistryFigure()
    # No worked answer of a model's setup yet (docs/FORMAL_READER.md).
    formal: None = None
    graph_facts: None = None

    def enabled(self, settings: Settings) -> bool:
        return settings.chemistry_enabled

    def asks(self, text: str, *, has_image_attachment: bool = False) -> bool:
        return is_chemistry_question(text)

    def reads(self, text: str) -> bool:
        from app.modules.chemistry.extract import extract_chemistry_intent

        return extract_chemistry_intent(text) is not None

    def asks_of(self, setup: str, question: str) -> bool:
        # Its readers take the joined line whole, so the setup claims any question after
        # it; one that names something the problem never does is about that instead.
        from app.modules.turn_reading.question_kinds import names_beyond

        return not names_beyond(setup, question)

    def fast_lane(self, text: str, *, tools_on: bool, claimed: bool = True) -> bool | None:
        # A chemistry answer's card is the server's: the fast model only presents it. A
        # line chemistry was not given has no say here.
        return True if claimed else None

    def instant_reply(self, text: str, *, prior_reply: str | None) -> str | None:
        return None

    def warm(self) -> None:
        # A worker's first chemistry solve otherwise imports the solvers, the unit tables and
        # the element data inside that solve's 5 s budget: under load the first question
        # after a restart ("How many moles are in 36 g of water?") timed out, unverified.
        from app.modules.chemistry.context import warm_chemistry_solve

        warm_chemistry_solve()

    def solve_timeouts(self) -> AbstractContextManager[list[str]]:
        return nullcontext([])

    async def solve(self, request: SubjectRequest, settings: Settings) -> SubjectAugmentation:
        if not settings.chemistry_enabled:
            return SubjectAugmentation(None, None, None)
        from app.modules.chemistry.context import build_chemistry_augmentation
        from app.modules.chemistry.parts import solve_chemistry_parts
        from app.modules.chemistry.questions import MORE_QUESTIONS_NOTE, asks_more_questions
        from app.modules.chemistry.reading import chemistry_text_for_solve
        from app.modules.chemistry.reply_policy import attach_chemistry_fence_hint
        from app.services.stem.question_parts import ONE_PART_NOTE

        text = chemistry_text_for_solve(request.text)
        # A message of several questions, each verified on its own, is answered in parts.
        parted = await solve_chemistry_parts(text, settings)
        if parted is not None:
            return parted
        block, verified, declined, unanswerable = await build_chemistry_augmentation(
            text, settings, redis=request.redis
        )
        if block and verified is not None and ONE_PART_NOTE not in block:
            # Read whole, the message's one result answers one of its questions: the model
            # answers the rest (no instant reply does, ``direct``).
            if asks_more_questions(text, verified.result.answer):
                block = f"{block}\n{MORE_QUESTIONS_NOTE}"
        if block:
            block = attach_chemistry_fence_hint(block)
        return SubjectAugmentation(
            subject="chemistry" if block or verified else None,
            prompt_block=block,
            verified=verified,
            unverified=declined,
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
        del verified_request_text
        from app.modules.chemistry.block import VerifiedChemistry
        from app.modules.chemistry.direct import maybe_direct_chemistry_reply

        if not isinstance(verified, VerifiedChemistry):
            return None
        return maybe_direct_chemistry_reply(
            verified,
            has_image_attachment=has_image_attachment,
            user_text=user_text,
        )

    def answers_part(
        self, verified: VerifiedSolveBlock, asked: int
    ) -> tuple[VerifiedSolveBlock, str] | None:
        from app.modules.chemistry.block import VerifiedChemistry
        from app.services.stem.question_parts import ONE_PART_NOTE

        if not isinstance(verified, VerifiedChemistry):
            return None
        # A result answers a line per quantity (``Δm``, ``E``, ``E/A``): as its own direct
        # reply's check counts them (``atom_particles.asks_more_particles``).
        answered = len([line for line in verified.result.answer.splitlines() if line.strip()])
        if asked <= max(answered, 1):
            return None
        return verified, ONE_PART_NOTE


CHEMISTRY_SUBJECT = ChemistrySubject()
