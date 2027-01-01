"""Maths as the subject registry asks it (``services/subjects/registry``).

The adapter calls what maths already has: the verified block through ``tools.prompt``, the
direct reply through ``tools.direct``, and its prompt copy from ``reply_policy`` and
``followup``.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

from app.modules.math.drawing.contract import DRAW_CONTRACT
from app.modules.math.followup import (
    MATH_FOLLOWUP_HINT,
    answer_claim_problem,
    is_math_followup,
    math_working_followup_problem,
    offered_equation_problem,
    pronoun_math_problem,
    readable_standalone_answer,
    restated_math_problem,
)
from app.modules.math.reply_policy import MATH_REPLY_POLICY, math_prompt_hints
from app.modules.math.response_intent import (
    MathResponseIntent,
    MathResponseMode,
    classify_math_response_intent,
)
from app.modules.math.tools.direct_counting import (
    counting_hint,
    counting_picture,
    counting_reply,
    counting_token,
)
from app.modules.math.tools.direct_counting import counting_problem as counting_problem
from app.modules.math.tools.fraction_picture import fraction_pair as fraction_pair
from app.modules.math.tools.prompt import NOTHING_TO_GRAPH, build_math_augmentation

# What the subject order (services/subjects/order) asks maths of a line: its cue, and the
# two readers below.
from app.modules.math.tools.prompt import needs_symbolic_math as needs_symbolic_math
from app.modules.math.tools.work_specs import arithmetic_work_spec
from app.modules.turn_reading.continued_problem import adds_to_problem
from app.modules.turn_reading.see_request import asks_to_see_still
from app.services.solving import PhotoReading, SubjectAugmentation, VerifiedMathBlock
from app.services.stem.graph_facts import GraphFactReader
from app.services.subject_hints import SubjectHints

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.services.formal.answer import FormalAnswer
    from app.services.solving import VerifiedSolveBlock
    from app.services.stem.rounding_rule import Precision
    from app.services.subjects.registry import SubjectRequest


async def counting_lesson(
    problem: str,
    settings: Settings,
    *,
    mode: Literal["show", "try", "hint"],
    line: str,
    chat: Sequence[tuple[str, str]] = (),
) -> tuple[VerifiedMathBlock, str] | None:
    """Verify again on this turn. Never reuse a previous answer or model drawing."""
    _, verified = await build_math_augmentation(problem, settings, needs_math=True)
    if verified is None:
        return None
    spec = arithmetic_work_spec(verified)
    token = counting_token(chat, line)
    picture = counting_picture(spec, token=token) if spec is not None else None
    if picture is None or picture.answer != verified.canonical_answer:
        return None
    if mode == "hint" or not classify_math_response_intent(line).reveal_answer:
        hint = MathResponseIntent(mode=MathResponseMode.HINT, reveal_answer=False, referential=True)
        return replace(verified, response_intent=hint), counting_hint(picture)
    intent = MathResponseIntent(mode=MathResponseMode.EXPLAIN, referential=True)
    return replace(verified, response_intent=intent, counting_token=token), counting_reply(
        picture, manual=mode == "try"
    )


# A line that added to the open problem ("3", "the area"): the problem it completes.
PIECED_PROBLEM_NOTE = (
    "Read the last message together with the earlier ones it adds to: the problem to answer is: "
)

_HINTS = SubjectHints(
    math_prompt_hints,
    (MATH_REPLY_POLICY,),
    shared_math_ink=False,
    followup=(MATH_REPLY_POLICY, MATH_FOLLOWUP_HINT),
    # A turn asking to see a picture gets it beside the message (chat's ``figure_turn``).
    beside_visuals=(DRAW_CONTRACT,),
)


@dataclass(frozen=True)
class MathFollowups:
    def changed_problem(
        self, problem: str, changes: Sequence[tuple[str | None, str]]
    ) -> str | None:
        # An equation or expression has no units to say which part changes: the part the
        # read names, written once in the problem, gives way to one of its own kind. One
        # change only: two parts of one expression may overlap.
        if len(changes) != 1:
            return None
        ((given, new),) = changes
        if not given or problem.count(given) != 1 or ("=" in given) != ("=" in new):
            return None
        rewritten = problem.replace(given, new)
        return rewritten if rewritten != problem and MATH_SUBJECT.reads(rewritten) else None

    # An equation has no units to read a restated value by: a line maths claims is never
    # read as a change, and a change is the one part the read names.
    def restates(self, problem: str, line: str) -> bool:
        return False

    # An equation's numbers have no units to tell a new value by: chat reads its bare
    # numbers (``chat.decision.posed_read``).
    def states_new(self, problem: str, line: str) -> bool:
        return False

    def takes_every_change(
        self, problem: str, rewritten: str, line: str, new: Sequence[str]
    ) -> bool:
        # Every number the line writes is in the rewrite, as often: "What if it were
        # 5x + 3 = 13?" read as only 2x -> 5x would solve 5x + 3 = 7.
        from app.services.stem.problem_followup import stated_numbers

        return not stated_numbers(line) - stated_numbers(rewritten)

    def problem(
        self,
        query: str | None,
        recent: Sequence[Any],
        *,
        blocked: Callable[[str], bool] | None = None,
    ) -> str | None:
        # Its verified working first. "Do it" after the assistant wrote a new equation is
        # not a request to re-solve the user's earlier line: the offered equation is solved
        # instead. "check my answer: x = 6" is checked against the open problem, and
        # "simplify it" works on the user's last expression. Alone, each one used to be
        # solved as typed: ``x = 6`` verified itself and "it" was ``i t``.
        found = math_working_followup_problem(query, recent, blocked=blocked)
        if found is None:
            found = offered_equation_problem(query, recent)
        if found is None:
            found = (
                answer_claim_problem(query, recent, blocked=blocked)
                or pronoun_math_problem(query, recent, blocked=blocked)
                or restated_math_problem(query, recent, blocked=blocked)
            )
        return found

    def continues(
        self,
        query: str | None,
        recent: Sequence[Any],
        *,
        blocked: Callable[[str], bool] | None = None,
    ) -> bool:
        return is_math_followup(query, recent, blocked=blocked)

    def previous_result(self, reply: str) -> str | None:
        return readable_standalone_answer(reply)

    def continues_alone(self, line: str) -> bool:
        # "graph it" / "plot this equation" with no new formula.
        from app.modules.math.tools.graph_followup import is_graph_followup

        return is_graph_followup(line)

    def borrows_earlier(self, line: str) -> bool:
        from app.modules.math.tools.prompt import borrows_earlier_lines

        return borrows_earlier_lines(line)

    def asks_to_see(self, line: str, recent: Sequence[Any] | None = None) -> bool:
        return asks_to_see_still(line) and (recent is None or any(recent))

    def shown_problem(
        self, line: str, recent: Sequence[Any], referent: str | None = None, *, asked: bool = False
    ) -> str | None:
        # The curve or the shape of the message read as "it": never a photo of "it".
        from app.modules.math.tools.graph_followup import drawing_of

        return drawing_of(referent) if referent and (asked or asks_to_see_still(line)) else None


@dataclass(frozen=True)
class MathFence:
    """Maths finishes its own verified replies and every reply no subject verified (chat's
    finalize passes)."""

    def owns(self, verified: VerifiedSolveBlock | None) -> bool:
        return verified is None or verified.subject == "math"

    def needs_check(self, text: str, verified: VerifiedSolveBlock | None) -> bool:
        from app.modules.math.fence import needs_math_fence_validate

        return needs_math_fence_validate(text, _math_block(verified))

    def samples(self, text: str, verified: VerifiedSolveBlock | None) -> bool:
        from app.modules.math.fence import check_samples

        return check_samples(_math_block(verified))

    def check(
        self, text: str, verified: VerifiedSolveBlock | None, correct: bool, user_text: str
    ) -> str:
        from app.modules.math.fence import validate_math_fences_worker

        return validate_math_fences_worker(text, _math_block(verified), correct)

    def recover(self, text: str, verified: VerifiedSolveBlock | None) -> str:
        from app.modules.math.fence import replace_unclosed_graph_fence_safe

        canonical = verified.canonical_fence if verified is not None else None
        return replace_unclosed_graph_fence_safe(text, canonical)

    def cards(self, verified: VerifiedSolveBlock) -> tuple[str, ...]:
        from app.modules.math.cards import solver_cards

        block = _math_block(verified)
        return solver_cards(block) if block is not None else ()

    def drop_unverified_note(self, text: str) -> str:
        from app.modules.math.fence import tidy_and_drop_unverified_math_note

        return tidy_and_drop_unverified_math_note(text)

    def draws(self, text: str, settings: Settings) -> bool:
        # A chart the model wrote as a formula: the phone never evaluates one.
        from app.modules.math.chart_formula import has_formula_chart

        return has_formula_chart(text)

    async def named(self, text: str, settings: Settings) -> dict[str, str]:
        return {}

    def draw(self, text: str, settings: Settings, named: Mapping[str, str] | None = None) -> str:
        from app.modules.math.chart_formula import formula_charts_to_graphs

        return formula_charts_to_graphs(text, settings)

    def tidy(self, text: str, user_text: str, verified: VerifiedSolveBlock | None) -> str:
        # A graph drawn in text characters on a graph turn.
        from app.modules.math.text_plot import strip_text_plots_on_graph_turn

        return strip_text_plots_on_graph_turn(text, user_text, verified)

    def card_precision(
        self, question: str, value: float, places: int, unit: str
    ) -> Precision | None:
        return None  # the one rule

    def option_holding(
        self, verified: VerifiedSolveBlock, question: str, options: Sequence[str]
    ) -> int | None:
        from app.modules.math.card_options import option_holding

        block = _math_block(verified)
        return option_holding(block, options, question) if block is not None else None

    def option_workings(
        self, verified: VerifiedSolveBlock, question: str, options: Sequence[str]
    ) -> tuple[str | None, ...]:
        from app.modules.math.card_options import option_workings

        block = _math_block(verified)
        return option_workings(block, options, question) if block is not None else ()


def _math_block(verified: VerifiedSolveBlock | None) -> VerifiedMathBlock | None:
    """The turn's block when it is maths' (chat asks maths only when no peer verified)."""
    return verified if isinstance(verified, VerifiedMathBlock) else None


@dataclass(frozen=True)
class MathPhoto:
    """The equation in a turn's photo (``camera``), so SymPy can verify the answer."""

    async def read(
        self,
        content: str,
        *,
        image_attachments: list[tuple[str, str]],
        load_image: Callable[[str], Awaitable[tuple[str, bytes] | None]],
        settings: Settings,
        on_status: Callable[[str], Awaitable[None]] | None,
    ) -> PhotoReading:
        from app.modules.math.camera import read_camera_maths

        return await read_camera_maths(
            content,
            image_attachments=image_attachments,
            load_image=load_image,
            settings=settings,
            on_status=on_status,
        )


def _call_asked(raw_args: Any, user_texts: list[str], matched: str) -> bool:
    """The call computes what is asked, not a step toward it: f'(x) of the user's f is no
    answer to "the absolute maximum of f". The newest message asks when it names an
    operation ("now integrate it"); otherwise the question the call works on does, as the
    server reads it, and with no reading of its own, as its asking sentences ask."""
    from app.modules.math.match.asked_operations import (
        asked_operations,
        call_answers_reading,
        call_computes_the_ask,
    )
    from app.modules.math.schemas import is_declined
    from app.modules.math.tools.extract import extract_math_intent

    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
    except (TypeError, ValueError):
        return False
    if not isinstance(args, dict):
        return False
    reading = extract_math_intent(matched)
    if is_declined(reading):
        # A reader recognised that message's question and declined it: a call on a formula
        # in it (a count's condition) answers another question.
        return False
    newest = user_texts[0] if user_texts else matched
    if newest != matched and asked_operations(newest).named:
        return call_computes_the_ask(newest, args)
    if reading is not None:
        return call_answers_reading(args, reading)
    return call_computes_the_ask(matched, args)


@dataclass(frozen=True)
class MathTool:
    """The ``sympy`` model tool (``sympy_tool.py``), as the tool loop checks its calls."""

    def refuses(self, name: str, raw_args: Any, user_text: str) -> bool:
        # The trig solver owns all-real solutions: the tool schema cannot express the
        # requested interval or another domain.
        if name != "sympy":
            return False
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except (TypeError, ValueError):
            return False  # Let the registry report malformed arguments normally.
        if not isinstance(args, dict):
            return False
        if str(args.get("action") or "solve").strip().lower() != "solve":
            return False
        from app.modules.math.tools.extract import trig_domain_would_be_dropped

        return trig_domain_would_be_dropped(
            f"{args.get('lhs') or ''} {args.get('rhs') or ''}", user_text
        )

    def call_matches(self, raw_args: Any, user_texts: list[str]) -> str | None:
        from app.modules.math.tool_check import matched_user_text

        matched = matched_user_text(raw_args, user_texts)
        if matched is None or not _call_asked(raw_args, user_texts, matched):
            return None
        return matched

    def draws_curve(self, fence: dict[str, Any] | None) -> bool:
        from app.modules.math.text_plot import is_curve_fence

        return is_curve_fence(fence)

    def asks_for_earlier_curve(self, text: str) -> bool:
        from app.modules.math.text_plot import asks_for_an_earlier_curve

        return asks_for_an_earlier_curve(text)


@dataclass(frozen=True)
class MathFigure:
    """The picture a maths question asks to see, drawn from its own values (``figure``)."""

    async def draw(
        self, question: str, earlier: Sequence[str], settings: Settings, *, asked: bool = True
    ) -> str | None:
        from app.modules.math.figure.read import draw_figure

        return await draw_figure(question, earlier, settings, asked=asked)

    def shown(self, verified: VerifiedSolveBlock | None) -> bool:
        from app.modules.math.figure.substitutes import verified_picture

        return verified_picture(verified)

    def whole(self, text: str) -> bool:
        from app.modules.math.figure.substitutes import holds_whole_picture

        return holds_whole_picture(text)

    def adds_to(self, text: str, fence: str) -> bool:
        from app.modules.math.figure.substitutes import adds_to

        return adds_to(text, fence)

    def without_substitutes(self, text: str, fence: str, user_text: str = "") -> str:
        from app.modules.math.figure.substitutes import without_substitutes

        return without_substitutes(text, fence)

    def contract_for(self, question: str, asked: bool, *, graph: bool = False) -> str:
        return DRAW_CONTRACT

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
        from app.modules.math.drawing.build import drawn_fences

        return await sympy_executor.run_sympy(
            drawn_fences,
            list(descriptions),
            list(texts),
            reply,
            facts,
            timeout=settings.stem_solve_timeout_seconds,
        )

    def without_drawn_substitutes(self, text: str, user_text: str = "") -> str:
        from app.modules.math.figure.substitutes import without_drawn_substitutes

        return without_drawn_substitutes(text, user_text)


@dataclass(frozen=True)
class MathFormal:
    """A word problem no reader of notation read: a model writes it down as maths and the
    server solves it (``math.formal_read``): each part whose setup answer agrees with the
    server's; None with none."""

    async def answer(
        self, question: str, settings: Settings, *, model_alias: str | None = None
    ) -> FormalAnswer | None:
        from app.modules.math import formal_read

        return await formal_read.formal_answer(question, settings, model_alias=model_alias)

    async def second(
        self, question: str, settings: Settings, *, model_alias: str, wait: float
    ) -> FormalAnswer | None:
        from app.modules.math import formal_read
        from app.services.formal.second import second_answer

        return await second_answer(
            formal_read.formal_answer, question, settings, model_alias=model_alias, wait=wait
        )


def curve_request(text: str) -> bool:
    """A point of a stated curve asked ("h = 20t - 5t^2, find the maximum height"): maths'
    calculus reads it, though physics' cue may claim the line."""
    from app.modules.math.tools.school.curve_points import extract_curve_point_intent

    return extract_curve_point_intent(text) is not None


def names_chart_not_curve(text: str) -> bool:
    """A chart of the user's own numbers, read with maths' intent (no curve in it)."""
    from app.modules.math.tools.extract import extract_math_intent
    from app.modules.turn_reading.chart import chart_names_no_curve

    return chart_names_no_curve(text, extract_math_intent)


@dataclass(frozen=True)
class MathSubject:
    name: Literal["math"] = "math"
    hints: SubjectHints = _HINTS
    # The phone's "Calculating" label.
    status_phase: str = "calculating"
    followups: MathFollowups = MathFollowups()
    fence: MathFence = MathFence()
    photo: MathPhoto = MathPhoto()
    tool: MathTool = MathTool()
    figure: MathFigure = MathFigure()
    # A word problem's answer, worked out by the server from a model's setup
    # (docs/FORMAL_READER.md).
    formal: MathFormal = MathFormal()
    graph_facts: None = None

    def enabled(self, settings: Settings) -> bool:
        return settings.math_tools_enabled

    def asks(self, text: str, *, has_image_attachment: bool = False) -> bool:
        return needs_symbolic_math(text, has_image_attachment=has_image_attachment)

    def reads(self, text: str) -> bool:
        from app.modules.math.tools.extract import extract_math_intent

        return extract_math_intent(text) is not None

    def asks_of(self, setup: str, question: str) -> bool:
        # Its readers take the joined line whole, so the setup claims any question after
        # it; one that names something the problem never does is about that instead.
        from app.modules.turn_reading.question_kinds import names_beyond

        return not names_beyond(setup, question)

    def fast_lane(self, text: str, *, tools_on: bool, claimed: bool = True) -> bool | None:
        """SymPy already covers these; a reasoning model only writes a CoT essay.

        Keep equations / calculus / graphs on the maths lane (False). Bare factorial
        ("4!") and "what is 1+1" style arithmetic stay on the fast model. A line maths was
        not given has no say here.
        """
        if not claimed:
            return None
        from app.modules.math.match import (
            bare_arithmetic_expr,
            combinatorics_signal,
            prepare,
            written_arithmetic_request,
        )

        cleaned = prepare(text)
        if not cleaned:
            return False
        sig = combinatorics_signal(cleaned)
        if sig is not None and sig[0] == "factorial":
            return True
        # Same whole-message helper as the SymPy gate — a lone "1+1" inside a
        # harder question must not keep the turn on the fast model.
        return (
            bare_arithmetic_expr(cleaned) is not None
            or written_arithmetic_request(cleaned) is not None
        )

    def instant_reply(self, text: str, *, prior_reply: str | None) -> str | None:
        # "3x" alone: what it means, an example, what to ask next.
        from app.modules.math.match import bare_expression_reply

        return bare_expression_reply(text, prior_assistant=prior_reply)

    def warm(self) -> None:
        from app.modules.math.sympy_warmup import warm_math_worker

        warm_math_worker()

    def solve_timeouts(self) -> AbstractContextManager[list[str]]:
        # A pre-solve that ran out of time: the tool loop does not run it again.
        from app.modules.math.tools.solve_timeouts import recording

        return recording()

    async def solve(self, request: SubjectRequest, settings: Settings) -> SubjectAugmentation:
        block, math_verified = await self._augmentation(request, settings)
        return SubjectAugmentation(
            subject="math",
            prompt_block=block,
            verified=math_verified,
            # Asking which function to graph is not an unverified answer.
            unverified=(
                block is not None and math_verified is None and block is not NOTHING_TO_GRAPH
            ),
        )

    async def _augmentation(
        self, request: SubjectRequest, settings: Settings
    ) -> tuple[str | None, VerifiedMathBlock | None]:
        block, math_verified = await build_math_augmentation(
            request.math_text,
            settings,
            has_image_attachment=request.has_image_attachment,
            image_math_extract=request.image_math_extract,
            needs_math=True,
            prior_user_messages=request.prior_user_messages,
            response_intent_text=request.response_intent_text,
        )
        line = request.response_intent_text
        if block is None or line is None or not adds_to_problem(line):
            return block, math_verified
        # "3" alone was read as anything but the triangle's third side (2026-11-09).
        return f"{PIECED_PROBLEM_NOTE}{request.math_text}\n\n{block}", math_verified

    def direct_reply(
        self,
        verified: VerifiedSolveBlock,
        user_text: str,
        *,
        has_image_attachment: bool,
        verified_request_text: str | None,
    ) -> str | None:
        if not isinstance(verified, VerifiedMathBlock):
            return None
        from app.modules.math.tools.direct import maybe_direct_math_reply

        # "5" after "A rectangle 3 by" asks what the whole problem asks, so the problem is
        # what the reply's guards read, as physics' ``solved_text`` does.
        if verified_request_text is not None and adds_to_problem(user_text):
            user_text = verified_request_text
        return maybe_direct_math_reply(
            verified,
            user_text,
            has_image_attachment=has_image_attachment,
            verified_request_text=verified_request_text,
        )

    def answers_part(
        self, verified: VerifiedSolveBlock, asked: int
    ) -> tuple[VerifiedSolveBlock, str] | None:
        # A block answers one result, or each of the question's parts it verified; an ask
        # beside them goes to the model, which wrote only the block's (the ladder's height
        # without its angle, QA chat, 2026-12-09) until told the rest is its own.
        from app.modules.math.tools.block.measures import CARD_PARTS
        from app.services.solving import VerifiedMathBlock
        from app.services.stem.question_parts import PARTIAL_RESULT_NOTE

        if not isinstance(verified, VerifiedMathBlock) or verified.partial:
            return None
        # A card of several values ("C ≈ 18.85, A ≈ 28.27", gcd and lcm, a system's "x = 3,
        # y = 2") answers each: its parts, or its named values.
        card = verified.display_answer or verified.canonical_answer or ""
        values = max(len(CARD_PARTS.split(card)), card.count("="))
        answered = max(1, len(verified.question_parts), values)
        if asked <= answered:
            return None
        return replace(verified, partial=True), PARTIAL_RESULT_NOTE


MATH_SUBJECT = MathSubject()
