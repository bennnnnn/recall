"""Phase B/C: fetch a verified subject solve, then inject it.

Live web results come from the tool loop, after this; the pre-stream search and
its LLM classifier never ran in production and are gone.
"""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING, Any

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.readings import read_off_loop
from app.modules.chat.decision.posed_read import (
    may_refer_to_a_problem,
    posed_for_turn,
    states_new_values,
)
from app.modules.chat.decision.referent_read import (
    Referent,
    asks_for_a_referent,
    chat_before,
    continuation_for_turn,
    problem_end,
    referent_for_turn,
)
from app.modules.chat.figure_turn import (
    checking_motion_answer,
    earlier_user_lines,
    read_shows_it,
    will_draw,
)
from app.modules.chat.message_notes import without_reader_note
from app.modules.chat.practice_shown import practice_to_show
from app.modules.chat.prompt.prompt_builder import SubjectFetch, fetch_subject, inject_subject_block
from app.modules.chat.quiz_cards import last_reply_cards
from app.modules.chat.reply_language import allows_english_lesson
from app.modules.chat.school_problem import chat_holds_a_school_problem
from app.modules.chat.turn_prep.followups import (
    SubjectFollowup,
    counting_followup,
    resolve_posed_followup,
    resolve_subject_followup,
    role_content_dicts,
)
from app.modules.chat.turn_prep.instant import location_not_set_reply
from app.modules.chat.turn_prep.mode import _should_augment_web_and_tools
from app.modules.chat.turn_prep.reading import (
    ask_turn_readings,
    plan_of,
    subject_of,
)
from app.modules.chat.turn_prep.request import TurnIdentity, TurnRequest
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.chat.whole_question import answers_with, whole_question_fetch
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.chat.worked.worked_turn import (
    asks_its_answer_alone,
    checks_stated_results,
    with_layout_contract,
    with_question_in_parts_note,
    with_result_check_contract,
    worked_layout,
)
from app.modules.turn_reading.plan import TurnPlan, solved_parts
from app.modules.web_search.subject import (
    collect_prior_user_messages as _prompt_prior_user_messages,
)
from app.services.solving import VerifiedPhysicsBlock, VerifiedSolveBlock
from app.services.subjects.dispatch import (
    LabelledQuestions,
    SubjectName,
    read_direct_reply,
    read_subject,
)
from app.services.subjects.registry import SUBJECTS

if TYPE_CHECKING:
    from app.services.subjects.registry import MoneyTurn

# Earlier user lines a follow-up may take its problem from.
_PRIOR_USER_LINES = 8


@dataclass
class Augmentation:
    prompt_messages: list[dict[str, str]]
    verified_subject: VerifiedSolveBlock | None = None
    solver_unverified: bool = False
    unverified_subject: str | None = None
    # A reply both halves of a two-part question already rendered.
    direct_text: str | None = None
    # The message asks for more than its solve: the model answers the rest.
    asks_more: bool = False
    # SymPy ran out of time on the turn's problem: the tool loop does not run it again.
    solve_timed_out: bool = False
    # The message's subject, as the subject order read it.
    subject: SubjectName | None = None
    # The problem a follow-up points back to ("draw it", "now with 25 m/s"), as its
    # subject rewrote it: what a picture of it is checked against (``drawing_turn``).
    followup_problem: str | None = None
    # A calculation nothing verified: the model writes a ```worked block (``worked_turn``).
    worked: WorkedLayout | None = None
    # The question as written has no answer: the subject's note says why, and nothing is
    # worked out (``SubjectAugmentation.unanswerable``).
    unanswerable: bool = False

    async def direct_reply(
        self, request: TurnRequest, followup: SubjectFollowup, settings: Settings
    ) -> str | None:
        """The reply the verified solve writes itself, when the turn needs no model."""
        if self.direct_text:
            return self.direct_text
        if self.verified_subject is None or self.asks_more:
            return None
        if self.verified_subject.solved_questions:
            return None  # a worksheet some questions of which nothing solved: the model's
        return await read_direct_reply(
            self.verified_subject,
            request.content,
            settings,
            has_image_attachment=request.has_image_attachment,
            # The problem a follow-up solved again ("what if the voltage doubled?"): the
            # verified result answers it, not the line.
            verified_request_text=followup.math if followup.math is not None else followup.physics,
        )


async def gather_and_inject(
    request: TurnRequest,
    identity: TurnIdentity,
    settings: Settings,
    redis: Redis,
    prompt_messages: list[dict[str, str]],
    followup: SubjectFollowup,
    *,
    instant_reply: str | None,
    money: bool = False,
    referent: Referent | None = None,
) -> Augmentation:
    """Phase B/C for one turn. A turn the gate turns away keeps its prompt as built.

    A money turn (``turn_prep.money``) has its numbers worked already: no subject solve.
    """
    if money:
        return Augmentation(prompt_messages)
    if picks_a_card_option(request):
        # "(5,3)" answering a card whose options are vectors: graded against the card, never
        # read as a point to solve and stamped on the next lesson's example (leo#34).
        note_prompt_rule("subject.card_option")
        return Augmentation(prompt_messages)
    mode = identity.mode
    plan = plan_of(request.content, settings)
    detected_subject = await read_subject(
        _mixed_solve(plan) or request.content,
        settings,
        has_image_attachment=request.has_image_attachment,
        image_math_extract=request.image_math_extract,
    ) or await _parts_subject(request, settings, plan)
    needs_subject = _turn_needs_subject(request, settings, followup, detected_subject)
    if not _should_augment_web_and_tools(
        instant_reply=instant_reply,
        lightweight=mode.lightweight,
        minimal_personal=mode.minimal_personal,
        day_planning=mode.day_planning,
        ambiguous_nearby=identity.geo.ambiguous_nearby,
        rich_context=mode.rich_context,
        needs_subject=needs_subject,
    ):
        return Augmentation(prompt_messages, subject=detected_subject)

    # Phase B: the subject solve. Phase C: inject it before the last user message.
    with ExitStack() as stack:
        timed_out = [stack.enter_context(adapter.solve_timeouts()) for adapter in SUBJECTS]
        fetched = await _fetch_subject_with_priors(
            request, identity, settings, redis, prompt_messages, followup, plan, referent
        )
    fetched = _readable_fetch(request, identity, prompt_messages, followup, fetched, referent)
    asks_more = plan.multi and any(part.kind != "solve" for part in plan.parts)
    messages = for_the_solve(
        inject_subject_block(prompt_messages, fetched.subject_block),
        fetched.verified,
        asks_more=asks_more,
    )
    # "Answer in Spanish:", "Explain every step.": the instant answers read none of it.
    # A fact a question already opens with is read, but one problem's context is only orders.
    spoken_to = plan.multi and (
        bool(plan.facts and plan.context)
        or not any(plan.context in part.text for part in plan.parts)
    )
    return Augmentation(
        prompt_messages=messages,
        verified_subject=fetched.verified,
        solver_unverified=fetched.solver_unverified,
        unverified_subject=fetched.unverified_subject,
        direct_text=None if spoken_to else fetched.direct_text,
        asks_more=asks_more or spoken_to,
        solve_timed_out=any(timed_out),
        subject=detected_subject,
        unanswerable=fetched.unanswerable,
    )


def _carries_a_result(block: VerifiedSolveBlock) -> bool:
    """Not a physics picture alone ("show the forces on a hanging mass"): that reply explains
    the picture in prose, which the layout note still shapes."""
    return not (
        isinstance(block, VerifiedPhysicsBlock)
        and block.physics_intent is None
        and block.symbolic_request is None
        and not (block.canonical_answer or block.display_answer)
    )


def for_the_solve(
    messages: list[dict[str, str]], verified: VerifiedSolveBlock | None, *, asks_more: bool
) -> list[dict[str, str]]:
    """A verified solve's reply is its worked layout: the scan-layout note has nothing to say
    to it, unless the message asks for more than the solve or the block is a picture alone."""
    if verified is None or asks_more or not _carries_a_result(verified):
        return messages
    note_prompt_rule("subject.no_reader_note")
    return without_reader_note(messages)


def _readable_fetch(
    request: TurnRequest,
    identity: TurnIdentity,
    prompt_messages: list[dict[str, str]],
    followup: SubjectFollowup,
    fetched: SubjectFetch,
    referent: Referent | None = None,
) -> SubjectFetch:
    """The fetch held to the whole question it answers (``whole_question``): the message,
    the problem a follow-up solves again, and the earlier lines a terse follow-up borrows
    ("graph it" plots the last plottable line; a fragment such as "5" continues the open
    equation). Any of them unread, written in another language or with a number its
    writer's locale reads otherwise, and the result goes."""
    content = request.content
    borrowed: list[str] = []
    if any(adapter.followups.borrows_earlier(content) for adapter in SUBJECTS):
        borrowed = _prior_user_lines(request, prompt_messages, referent)
    return whole_question_fetch(
        content,
        fetched,
        locale=identity.user.locale,
        problems=(followup.math, followup.chemistry, followup.physics, *borrowed),
    )


def _mixed_solve(plan: TurnPlan) -> str | None:
    """The one maths, physics or chemistry request of a message that asks for more.

    "Solve 2x + 5 = 17 and also what's the weather in Paris" is solved from its own
    words: the whole line read as one problem lost the verification.
    """
    solves = plan.of_kind("solve")
    one = plan.multi and len(solves) == 1 and not plan.worksheet
    return solves[0].text if one else None


async def _parts_subject(
    request: TurnRequest, settings: Settings, plan: TurnPlan
) -> SubjectName | None:
    """The subject of a message of separate problems no subject reads whole ("A car goes
    100 m in 5 s; find its speed. A train goes 300 m in 10 s; find its speed."): its first
    part's (``solved_parts``), as the turn's reading takes it. Each part is still solved
    with its own."""
    for part in solved_parts(plan):
        subject = await read_subject(
            part.text, settings, has_image_attachment=request.has_image_attachment
        )
        if subject is not None:
            return subject
    return None


def _solve_parts(plan: TurnPlan) -> tuple[str, ...]:
    """The separate questions of a message that holds several, each solved on its own:
    "A ball is dropped from 20 m. What is its speed after 1 s? How long does it take to
    reach the ground?" is two (``turn_prep.intents``)."""
    if plan.worksheet:
        return tuple(part.text if part.kind == "solve" else "" for part in plan.parts)
    solves = plan.of_kind("solve")
    return tuple(part.text for part in solves) if len(solves) >= 2 else ()


def _turn_needs_subject(
    request: TurnRequest,
    settings: Settings,
    followup: SubjectFollowup,
    detected_subject: SubjectName | None,
) -> bool:
    """Whether a subject whose switch is on solves the turn: the line is its, a follow-up
    solves its earlier problem again, or the line alone continues its last one ("graph
    it"). A search is the reply's own call (``tool_loop.reply_calls``), never read here."""
    return any(
        adapter.enabled(settings)
        and (
            detected_subject == adapter.name
            or followup.problem_of(adapter.name) is not None
            or adapter.followups.continues_alone(request.content)
        )
        for adapter in SUBJECTS
    )


async def _fetch_subject_with_priors(
    request: TurnRequest,
    identity: TurnIdentity,
    settings: Settings,
    redis: Redis,
    prompt_messages: list[dict[str, str]],
    followup: SubjectFollowup,
    plan: TurnPlan,
    referent: Referent | None,
) -> SubjectFetch:
    priors = _prior_user_lines(request, prompt_messages, referent)
    return await fetch_subject(
        request.content,
        settings,
        prior_user_messages=priors,
        has_image_attachment=request.has_image_attachment,
        image_math_extract=request.image_math_extract,
        math_followup_problem=followup.math,
        chemistry_followup_problem=followup.chemistry,
        physics_followup_problem=followup.physics,
        show_motion=referent.motion or referent.replay if followup.physics and referent else None,
        on_status=request.on_status,
        redis=redis,
        subject_text=_mixed_solve(plan),
        parts=_solve_parts(plan),
        parts_answer_all=all(part.kind == "solve" for part in plan.parts),
        parts_one_problem=plan.one_problem,
        worksheet=LabelledQuestions(
            tuple(part.shown_label for part in plan.parts),
            partial(answers_with, locale=identity.user.locale),
            plan.facts,
        )
        if plan.worksheet
        else None,
    )


def _prior_user_lines(
    request: TurnRequest, prompt_messages: list[dict[str, str]], referent: Referent | None
) -> list[str]:
    """Earlier user lines can hold the problem a follow-up refers to. They come from the
    prompt's own history: a second read of the messages raced the current line. When a model
    read which one "draw it" means (``referent_read``), only that one is read: "graph it"
    after "What's the capital of France?" draws no older curve. A read that named none is
    no read: "graph it" to "Want me to graph it?" still finds the curve, however far back."""
    if referent is not None and referent.problem:
        return [referent.problem]
    return _prompt_prior_user_messages(prompt_messages, request.content)[-_PRIOR_USER_LINES:]


async def _reply_for_followup(
    request: TurnRequest,
    settings: Settings,
    followup: SubjectFollowup,
    referent: Referent | None,
    augmented: Augmentation,
) -> str | None:
    """Replay a verified scene when requested, leaving extra questions to the model."""
    if (
        referent
        and referent.replay
        and (followup.physics or followup.chemistry)
        and not augmented.asks_more
    ):
        from app.modules.chat.drawn_picture import replay_scene

        scene = replay_scene(augmented.verified_subject)
        if scene is not None:
            return scene
    # A general request to see the problem, recognized only by the read, gets a
    # picture with the model's explanation instead of the solver's working again.
    if (
        referent is not None
        and followup.found
        and (referent.motion or not asks_for_a_referent(request.content))
    ):
        return None
    return await augmented.direct_reply(request, followup, settings)


async def _posed_request(
    request: TurnRequest, settings: Settings, problem: str, requirements: str | None
) -> TurnRequest:
    """Read the offered problem as if typed, in the same pool as an ordinary request."""
    if requirements:
        problem += f"\n{requirements}"
    request = replace(request, content=problem)
    await read_off_loop(
        ask_turn_readings,
        problem,
        prior_user=None,
        prior_model=None,
        lesson_active=False,
        has_image_attachment=request.has_image_attachment,
        settings=settings,
        timeout=settings.subject_read_timeout_seconds,
    )
    return request


async def augment_after_prompt(
    request: TurnRequest,
    identity: TurnIdentity,
    settings: Settings,
    redis: Redis,
    prompt_messages: list[dict[str, str]],
    instant_reply: str | None,
    money: MoneyTurn | None,
) -> tuple[Augmentation, str | None]:
    """Phases B and C after the prompt: a follow-up's subject, the verified solve (none for a
    money turn, whose numbers are worked already), and a reply the solve writes itself."""
    if (
        instant_reply is None
        and money is None
        and settings.math_tools_enabled
        and allows_english_lesson(
            request.content,
            chat_before(reads_window(request), request.content),
            identity.user.custom_instructions,
            identity.user.locale,
        )
        and not (request.holds_attachment or request.has_image_attachment)
    ):
        counting = await counting_followup(request.content, reads_window(request), settings)
        if counting is not None:
            if request.timing is not None:
                request.timing.mark_phase("augment_done")
                request.timing.mark_prompt_ready()
            problem, verified, reply = counting
            return Augmentation(
                prompt_messages, verified_subject=verified, subject="math", followup_problem=problem
            ), reply
    # "thanks", and a bare "ok" or "yes" that answers the reply: no problem to read for.
    mode = identity.mode
    followup, referent = await _turn_followup(
        request,
        settings,
        prompt_messages,
        small_talk=mode.lightweight or mode.lightweight_reason == "answers_offer",
        # A reply the server already has (the time in Tokyo, a money card) shows no problem.
        answered=instant_reply is not None or money is not None,
    )
    if followup.asked is not None:
        request = await _posed_request(request, settings, followup.asked, followup.requirements)
    if instant_reply is None:
        instant_reply = location_not_set_reply(
            request.content, identity.geo, followup, role_content_dicts(prompt_messages)
        )
    augmented = await gather_and_inject(
        request,
        identity,
        settings,
        redis,
        prompt_messages,
        followup,
        instant_reply=instant_reply,
        money=money is not None,
        referent=referent,
    )
    timing = request.timing
    if timing is not None:
        timing.mark_phase("augment_done")
        timing.mark_prompt_ready()
    if instant_reply is None:
        instant_reply = await _reply_for_followup(request, settings, followup, referent, augmented)
    subject = augmented.subject or followup.subject
    # A question with no answer as written is answered by the note that says why.
    answered = bool(
        instant_reply is not None or augmented.verified_subject or money or augmented.unanswerable
    )
    lightweight = identity.mode.lightweight
    plan = plan_of(request.content, settings)
    augmented.worked = worked_layout(
        request.content,
        subject,
        settings,
        answered=answered,
        lightweight=lightweight,
        several_requests=plan.several_requests,
    )
    owner = followup.subject
    augmented.followup_problem = (
        followup.problem_of(owner) if owner is not None else None
    ) or followup.asked
    turn = {"lightweight": lightweight, "several_requests": plan.several_requests}
    if augmented.worked is not None or (
        not answered and asks_its_answer_alone(request.content, subject, **turn)
    ):
        augmented.prompt_messages = with_layout_contract(
            augmented.prompt_messages, augmented.worked, request.content, subject, **turn
        )
    elif plan.one_problem and instant_reply is None and augmented.verified_subject is not None:
        augmented.prompt_messages = with_question_in_parts_note(
            augmented.prompt_messages, plan.questions()
        )
    elif checks_stated_results(
        request.content, subject, answered=answered, lightweight=lightweight
    ):
        augmented.prompt_messages = with_result_check_contract(augmented.prompt_messages)
    return augmented, instant_reply


async def _posed_subject(
    request: TurnRequest, settings: Settings, recent: list[Any]
) -> SubjectName | None:
    subject = subject_of(
        request.content,
        has_image_attachment=request.has_image_attachment,
        chemistry_enabled=settings.chemistry_enabled,
    )
    # A long restatement can name only a value with units and ask for a redraw.
    # The prior subject still has to verify a matching dimension and no new problem.
    if (
        subject is None
        and not may_refer_to_a_problem(request.content, recent)
        and may_refer_to_a_problem(request.content, recent, claimed=True)
    ):
        exchanges = chat_before(recent, request.content)
        end = problem_end(exchanges)
        if end >= 2 and exchanges[end - 2][0] == "user":
            subject = await read_off_loop(
                subject_of,
                exchanges[end - 2][1],
                chemistry_enabled=settings.chemistry_enabled,
                timeout=settings.subject_read_timeout_seconds,
            )
    return subject


async def _turn_followup(
    request: TurnRequest,
    settings: Settings,
    prompt_messages: list[dict[str, str]],
    *,
    small_talk: bool,
    answered: bool = False,
) -> tuple[SubjectFollowup, Referent | None]:
    """The earlier problem the line follows up, and what "it" is in "draw it"."""
    # What "it" is: the turn's read, kept since the photo intercept asked it. And the
    # problem "3" or "the area" continues, which a model reads too.
    recent = reads_window(request)
    # "Show me how" while a practice problem is open: that problem, as if typed, before any
    # earlier problem a "how" could point back to (``practice_shown``). A "thanks" waits for
    # no read on its account.
    skip_read = small_talk or answered or request.has_image_attachment
    own_subject = (
        None
        if skip_read or not recent
        else subject_of(
            request.content,
            has_image_attachment=False,
            chemistry_enabled=settings.chemistry_enabled,
        )
    )
    shown = (
        None if skip_read or own_subject is not None else await practice_to_show(settings, recent)
    )
    if shown is not None:
        note_prompt_rule("practice.shown")
        return SubjectFollowup(
            asked=shown.problem, requirements=None if shown.plain else request.content
        ), None
    # Whether the line asks to see what the chat is about, by the turn's read, when its
    # words do not say so: only after a reply, which "it" could be in.
    asked = await _asks_to_see_by_read(request, settings, recent, small_talk=small_talk or answered)
    referent = await referent_for_turn(settings, request.content, recent, asked=asked)
    continued = await continuation_for_turn(settings, request.content, recent)
    timeout = settings.subject_read_timeout_seconds
    # A shape the line asks to see is the figure's only when the figure will be drawn.
    figures = referent is not None and await will_draw(settings)
    history = role_content_dicts(prompt_messages)
    # The source selector may see a replay of the same data. An answer
    # check still needs feedback, even when the animation is unchanged.
    checking = False
    if referent and (referent.motion or referent.replay) and checking_motion_answer():
        checking = True
        referent = replace(referent, replay=False, motion=True)
    asked = asked or bool(referent and referent.motion)
    if referent and (asked or referent.replay):
        # The prompt flattens answer cards to text. Check the stored cards used by
        # the referent read before treating a replay as its original exchange.
        exchanges = chat_before(recent, request.content)
        end = problem_end(exchanges)
        if end < len(exchanges) and exchanges[end - 2] == ("user", referent.problem):
            history = role_content_dicts(exchanges[:end])
    followup = await read_off_loop(
        resolve_subject_followup,
        request.content,
        history,
        referent.problem if referent is not None else None,
        continued,
        figures,
        asked,
        bool(referent and referent.replay),
        checking,
        timeout=timeout,
    )
    if followup is not None and followup.found:
        return followup, referent
    # "Do it" after a problem the assistant posed: a model reads which problem, when the
    # line has no problem of its own and is no "thanks".
    # Selecting the source of a drawing does not resolve changed quantities.
    # Only accept a verified change against that very same source.
    changing = (
        referent is not None
        and referent.problem is not None
        and referent.motion
        and not checking
        and await read_off_loop(
            states_new_values, request.content, referent.problem, timeout=timeout
        )
    )
    if not small_talk and (referent is None or changing) and continued is None:
        subject = await _posed_subject(request, settings, recent)
        posed = await posed_for_turn(settings, request.content, recent, claimed=subject)
        if posed is not None and (
            referent is None or (posed.changed and posed.problem == referent.problem)
        ):
            followup = await read_off_loop(
                resolve_posed_followup,
                request.content,
                posed.problem,
                posed.reply,
                posed.changes if posed.changed else None,
                timeout=timeout,
            )
            if referent and followup and followup.physics:
                referent = replace(referent, problem=followup.physics, replay=False)
    return followup or SubjectFollowup(), referent


# The replies whose cards say the chat worked a problem: the last few exchanges.
_REPLIES_READ = 6


async def _asks_to_see_by_read(
    request: TurnRequest, settings: Settings, recent: list[Any], *, small_talk: bool
) -> bool:
    """Whether the turn's read says the line asks to see the problem the chat is about,
    when its words do not say so. Only a line with no problem of its own after a reply
    in a chat that holds a school problem waits for the read ("can u show me a picture"): small talk, a reply the server has
    already (an instant reply, a money card), a photo, and a question a subject reads alone
    ("solve 2x + 5 = 17") go on at once (review: every later turn of a chat waited for it
    before its solve)."""
    if not recent or small_talk or request.has_image_attachment:
        return False
    if asks_for_a_referent(request.content):  # the words ask: the referent read runs on them
        return False
    own = subject_of(
        request.content,
        has_image_attachment=request.has_image_attachment,
        chemistry_enabled=settings.chemistry_enabled,
    )
    if own is not None:
        # A subject can recognize the process named by a replay request even though
        # its data are in the previous turn. Let the decision distinguish these
        # from fresh problems only after a solved scene.
        from app.services.text.md_fence_scan import iter_fences

        last = next((m for m in reversed(recent) if getattr(m, "role", None) == "assistant"), None)
        if own != "chemistry" or not any(
            f.closed and f.lang == "chem_scene"
            for f in iter_fences(getattr(last, "content", None) or "")
        ):
            return False
    earlier = earlier_user_lines(recent, request.content)
    replies = [
        content
        for row in recent[-_REPLIES_READ:]
        if getattr(row, "role", None) == "assistant"
        and isinstance(content := getattr(row, "content", None), str)
    ]
    held = await chat_holds_a_school_problem(settings, earlier, replies)
    return held and await read_shows_it(settings)


def picks_a_card_option(request: TurnRequest) -> bool:
    """The message is, word for word, an option of a practice card the last reply set: an
    answer to it, which the turn grades by the card's key and no solver reads."""
    redone = getattr(request, "omit_message_ids", None) or set()
    window = [
        row
        for row in getattr(request, "recent_messages", None) or []
        if getattr(row, "id", None) not in redone
    ]
    cards = last_reply_cards(window)
    return any(card.option_said(request.content or "") is not None for card in cards)


def reads_window(request: TurnRequest) -> list[Any]:
    """The chat the turn's model reads see: a regenerate's window ends with the reply being
    redone, which is no part of the chat the line answers."""
    redone = request.omit_message_ids or set()
    return [row for row in request.recent_messages or [] if getattr(row, "id", None) not in redone]
