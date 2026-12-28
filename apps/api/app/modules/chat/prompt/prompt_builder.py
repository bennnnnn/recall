from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, NamedTuple
from uuid import UUID

from redis.asyncio import Redis

from app.core.aio import gather_or_cancel
from app.core.config import Settings
from app.core.readings import read_off_loop
from app.models.orm import Chat, User
from app.modules import memory as memory_service
from app.modules.attachments import service as attachments_service
from app.modules.chat.ordinary_prompt import OrdinaryPrompt
from app.modules.chat.practice_asked import practice_questions
from app.modules.chat.prompt.prompt_context import PromptContextBlocks, _load_context_blocks
from app.modules.chat.prompt.prompt_inject import append_after_history, inject_before_last_user
from app.modules.chat.prompt.prompt_memory import (
    apply_memory_command,
    is_work_turn,
    late_self_note,
    memory_saving_paused,
    memory_scope_for,
    recalls_shared_past,
)
from app.modules.chat.prompt.prompt_repeats import last_policy_parts, policies_once
from app.modules.chat.prompt.prompt_rules import render_rules
from app.modules.chat.prompt.prompt_sections import (
    CONTEXT_SECTIONS,
    EVERYDAY_USER_SECTIONS,
    NEARBY_CONTRACTS,
    STABLE_SECTIONS,
    TURN_SECTIONS,
    PromptSection,
    PromptTurn,
    everyday_shape,
    may_be_ordinary,
)
from app.modules.chat.prompt.prompt_window import (
    PromptWindow,
    history_messages,
    load_prompt_window,
)
from app.modules.chat.prompt_constants.everyday import EVERYDAY_RULES
from app.modules.chat.transport.stream_status import (
    StreamStatusFn,
    announced_if_slow,
    status_phase_for_subject,
)
from app.modules.chat.turn_prep.followups import read_prompt_inputs, role_content_dicts
from app.modules.chat.turn_trace import untraced
from app.modules.conversation import history_rag as chat_history_rag_service
from app.modules.memory.switch import memory_switch_on
from app.modules.turn_reading.plan import TurnPlan
from app.modules.turn_reading.turn import is_homework
from app.services.solving import VerifiedSolveBlock
from app.services.subjects.dispatch import (
    LabelledQuestions,
    SubjectName,
    build_subject_augmentation,
    read_subject,
)
from app.services.subjects.registry import SUBJECTS, MathImageExtract, subject_adapter
from app.services.time import time_context as time_context_service

if TYPE_CHECKING:
    from app.modules.memory import ChatMemoryDone, MemoryScope

logger = logging.getLogger(__name__)


class SubjectFetch(NamedTuple):
    """What one turn's subject solver found, before it is injected.

    Web results no longer come before the stream: the tool loop searches (the
    pre-stream search ran only with the loop off, which production never was).
    """

    subject_block: str | None
    verified: VerifiedSolveBlock | None
    # True when a subject solver was asked and verified nothing; changes the
    # wording of the prompt block.
    solver_unverified: bool
    # Set only when ``solver_unverified`` is.
    unverified_subject: str | None
    # A reply both halves of a two-part question already rendered.
    direct_text: str | None
    # The question as written has no answer (a -5 Ω resistor): no ```worked block.
    unanswerable: bool = False


async def fetch_subject(
    user_content: str,
    settings: Settings,
    *,
    prior_user_messages: list[str] | None = None,
    has_image_attachment: bool = False,
    image_math_extract: MathImageExtract | None = None,
    math_followup_problem: str | None = None,
    chemistry_followup_problem: str | None = None,
    physics_followup_problem: str | None = None,
    on_status: StreamStatusFn | None = None,
    redis: Redis | None = None,
    subject_text: str | None = None,
    parts: Sequence[str] = (),
    parts_answer_all: bool = False,
    parts_one_problem: bool = False,
    worksheet: LabelledQuestions | None = None,
) -> SubjectFetch:
    """The subject solver's block for this turn, WITHOUT mutating the prompt.

    ``subject_text``: the solve part of a message that asks for more (its plan).
    ``parts``: the plan's solve parts when it holds several, each solved on its own;
    ``parts_answer_all`` when they are the whole message (``build_subject_augmentation``),
    ``parts_one_problem`` when they ask about one problem, ``worksheet`` when they are a worksheet's
    questions.
    """
    math_user_content = math_followup_problem or subject_text or user_content
    subject_user_content = subject_text or user_content
    subject: SubjectName | None
    # "Draw it" after a projectile is physics' scene: a follow-up a subject resolved from
    # the chat comes before maths' reading of the line alone.
    if math_followup_problem is not None:
        subject = "math"
    elif chemistry_followup_problem is not None:
        subject = "chemistry"
        subject_user_content = chemistry_followup_problem
    elif physics_followup_problem is not None:
        subject = "physics"
        subject_user_content = physics_followup_problem
    elif (
        alone := next(
            (adapter for adapter in SUBJECTS if adapter.followups.continues_alone(user_content)),
            None,
        )
    ) is not None:
        subject = alone.name
    else:
        subject = await read_subject(
            subject_user_content,
            settings,
            has_image_attachment=has_image_attachment,
            image_math_extract=image_math_extract,
        )
    # The subject's label only for a solve that takes a while: a word read of the line
    # ("the 300mg limit") may name a subject the solve then finds nothing in, and a label
    # flashed for it says "Working through the physics…" over a question about eggs.
    labelled = (
        subject
        if on_status is not None
        and subject is not None
        and subject_adapter(subject).enabled(settings)
        else None
    )
    solving = build_subject_augmentation(
        subject_user_content,
        settings,
        math_user_content=math_user_content,
        has_image_attachment=has_image_attachment,
        image_math_extract=image_math_extract,
        prior_user_messages=prior_user_messages,
        response_intent_text=user_content if math_followup_problem is not None else None,
        detected_subject=subject,
        redis=redis,
        parts=() if math_followup_problem or physics_followup_problem else parts,
        parts_answer_all=parts_answer_all,
        parts_one_problem=parts_one_problem,
        worksheet=None if math_followup_problem or physics_followup_problem else worksheet,
    )
    subject_result = await (
        announced_if_slow(
            solving,
            on_status,
            status_phase_for_subject(labelled),
            found=lambda solved: bool(solved.prompt_block),
        )
        if labelled is not None
        else solving
    )
    return SubjectFetch(
        subject_block=subject_result.prompt_block,
        verified=subject_result.verified,
        solver_unverified=subject_result.unverified,
        unverified_subject=subject_result.subject if subject_result.unverified else None,
        direct_text=subject_result.direct_text,
        unanswerable=subject_result.unanswerable,
    )


def inject_subject_block(
    prompt_messages: list[dict[str, str]], subject_block: str | None
) -> list[dict[str, str]]:
    """The prompt with the subject block placed before the last user message.

    A solve block closes with its subject's reply policy, so the system prompt's copy
    goes (``prompt_repeats``).
    """
    if subject_block:
        return policies_once(inject_before_last_user(prompt_messages, subject_block))
    return prompt_messages


@dataclass
class PromptStats:
    """What the prompt drew on, for the turn's ``done``, and the shorter rules message the
    turn's read may choose (``ordinary_prompt``)."""

    # Memory sections loaded into the prompt, and the first three of their names.
    recalled: int = 0
    memory_hints: list[str] = field(default_factory=list)
    # Older messages the chat summary stands in for.
    context_summarized: int = 0
    # Messages and tokens after the summary's edge (``PromptWindow.history_size``).
    history_size: tuple[int, int] | None = None
    # The rules message for ordinary chat, when the turn may take one and it is shorter.
    ordinary: OrdinaryPrompt | None = None
    # The turn's words leave its layout open: the read may give it the ```steps card.
    steps_open: bool = False
    # Small talk built as play (``PromptTurn.plays``): the read adds no card, links or notes.
    plays: bool = False
    # The self answer's note, added when the self read says the line asks what Recall knows
    # and the prompt was built without it (``prompt_memory.late_self_note``).
    self_note: str | None = None


@dataclass(frozen=True)
class _ContextPlan:
    """What a turn loads beyond the recent window."""

    # Memory and integration context; a slim turn gets the name-only profile, a greeting
    # or social turn none.
    slim: bool
    load_memory: bool
    # "What did we decide last time": memory and past chats answer even a slim turn.
    recalls_shared_past: bool
    history_rag: bool
    # Which saved facts load: by query, with the profile, everything, or the work scope.
    memory_scope: MemoryScope = "query"


async def _context_plan(
    user: User,
    chat_id: UUID,
    settings: Settings,
    *,
    query_text: str | None,
    minimal_personal_context: bool,
    lightweight: bool,
    rich_context: bool,
    advice_memory: bool,
    probe_attachment_rag: bool,
) -> _ContextPlan:
    # If this chat has indexed attachment chunks, force rich context so a
    # casual follow-up ("what's on page 10?") still retrieves RAG chunks.
    # Without this, a lightweight query after uploading a PDF skips RAG
    # entirely and the user gets no document context on follow-ups.
    if not rich_context and settings.attachment_rag_enabled and probe_attachment_rag:
        try:
            rich_context = await attachments_service.chat_has_document_chunks(user.id, chat_id)
        except Exception:
            # The turn goes on without the chat's documents: production should see that.
            logger.warning(
                "has_chunks_for_chat probe failed for chat_id=%s", chat_id, exc_info=True
            )
    # Personal continuity only when this turn is actually about the user.
    # A normal question ("what is the capital of France") used to embed memory
    # and chat history on every non-greeting, which sat on the first token
    # for seconds before the model started.
    personal_context = (rich_context or advice_memory) and not lightweight
    # "How should I structure auth in my app?" needs the stack the user builds with,
    # not their city or job: the work scope, without a query embed.
    work_memory = not personal_context and not lightweight and is_work_turn(query_text)
    recalls_past = recalls_shared_past(query_text)
    # Memory off means no personal recall at all: no saved facts, no earlier chats.
    memory_on = memory_switch_on(user)
    # Any other turn but a greeting or homework reads memory too: "what job do I do again"
    # named nothing the word rules above know, and the reply said it had no job saved
    # (live QA, 2026-11-22). It reads with no query embed (the "ambient" scope): a small
    # store whole, from the cache, and the reply's model decides what bears on the question.
    gated = personal_context or work_memory or recalls_past
    ambient = (
        settings.memory_ambient_read_enabled
        and not gated
        and not lightweight
        and not is_homework(query_text or "")
    )
    scope = "work" if work_memory else memory_scope_for(query_text)
    return _ContextPlan(
        slim=minimal_personal_context or lightweight or not rich_context,
        load_memory=memory_on and (gated or ambient),
        recalls_shared_past=recalls_past,
        # Earlier chats before the reply only when the message refers back to one, or to all
        # they said ("what do you know about me"); any other turn reads saved memory, and its
        # model may call ``recall_chats``. Loaded for every personal turn, a camping chat's
        # "what can we cook" got an old recipe chat's ingredients as "you're bringing those
        # anyway", and a new landlord email copied an old chat's draft (2026-11-06).
        history_rag=bool(
            memory_on
            and (recalls_past or (minimal_personal_context and not lightweight))
            and settings.chat_history_rag_enabled
            and query_text
            and query_text.strip()
        ),
        memory_scope="ambient" if ambient and scope == "query" else scope,
    )


async def _window_and_practice(
    chat_id: UUID,
    chat: Chat | None,
    recent_all: list[Any],
    settings: Settings,
    *,
    query_text: str | None,
    omit_message_ids: set[UUID] | None,
    current_user_message_id: UUID | None,
    prior_count: int | None,
) -> tuple[PromptWindow, tuple[str, ...]]:
    """The history window and the chat's earlier practice cards, read side by side: each is
    its own short read, and the cards' waited on the window's (review, 2026-11-14)."""
    return await gather_or_cancel(
        load_prompt_window(
            chat_id,
            chat,
            recent_all,
            settings,
            query_text=query_text,
            omit_message_ids=omit_message_ids,
            current_user_message_id=current_user_message_id,
            prior_count=prior_count,
        ),
        practice_questions(chat_id, query_text, recent_all, omit=omit_message_ids),
    )


async def _history_rag_block(
    settings: Settings,
    user: User,
    query_text: str | None,
    *,
    vector: list[float] | None,
    exclude_message_ids: set[UUID],
    chat_id: UUID,
    client_timezone: str | None,
) -> str:
    # The context gather already attempted the history embed. None means no
    # chunks or a failed/timed-out embed; do not repeat that work serially.
    if vector is None:
        return ""
    # Each snippet is dated in the zone the turn's clock reads (the phone's, else the
    # profile's: ``history_rag.snippet_date``), and the asking chat is the turn's own.
    block = await chat_history_rag_service.retrieve_for_prompt(
        settings,
        user_id=user.id,
        query=query_text or "",
        exclude_message_ids=exclude_message_ids,
        query_vec=vector,
        timezone=time_context_service.effective_timezone(user.timezone, client_timezone),
        chat_id=chat_id,
    )
    # A snippet said before a forget still holds what it forgot: the reply is told to leave
    # that out.
    return await memory_service.holding_back(user.id, block)


def _assemble(
    turn: PromptTurn, window: PromptWindow, *, math_followup: bool, stats: PromptStats | None
) -> list[dict[str, str]]:
    """The two system messages, the history, then the turn's context and the contracts
    kept beside the user turn; ``stats`` gets the rules message for ordinary chat."""
    # A subject's reply policy stated twice keeps its copy closest to the user turn.
    stable, rules, context, nearby = last_policy_parts(
        render_rules(STABLE_SECTIONS, turn, table="stable"),
        render_rules(TURN_SECTIONS, turn, table="turn"),
        render_rules(CONTEXT_SECTIONS, turn, table="context"),
        render_rules(NEARBY_CONTRACTS, turn, table="nearby"),
    )
    if stats is not None:
        built = tuple("\n\n".join(parts) for parts in (stable, rules, context))
        stats.ordinary = _ordinary_prompt(turn, *built)
        stats.steps_open = turn.steps_open
        stats.plays = turn.plays
        stats.self_note = late_self_note(turn)
    messages = [
        *({"role": "system", "content": "\n\n".join(parts)} for parts in (stable, rules)),
        *history_messages(window, math_followup=math_followup),
    ]
    # Both go after the history, the contracts last, beside the user turn.
    for block in (context, nearby):
        if block:
            messages = append_after_history(messages, "\n\n".join(block))
    return messages


def _ordinary_prompt(
    turn: PromptTurn, stable: str, rules: str, context: str
) -> OrdinaryPrompt | None:
    """The turn for ordinary chat (``ordinary_prompt``) and as play (``play_turn``), beside the
    ``stable``, ``rules`` and ``context`` messages as built; None when it may take neither.
    Its everyday rendering is None when its words gave it a shape of its own ("My wife is
    driving me crazy" takes the disclosure pack), though the read may still call it play.
    Rendered untraced: the trace names what the turn sends (``read.ordinary_prompt``,
    ``read.play_prompt``)."""
    if not may_be_ordinary(turn):
        return None

    def told(sections: Sequence[PromptSection], shown: PromptTurn) -> str:
        return "\n\n".join(render_rules(sections, shown))

    played, everyday = replace(turn, play=True), replace(turn, ordinary=True)
    with untraced():
        return OrdinaryPrompt(
            built=(stable, rules, context),
            everyday=(
                EVERYDAY_RULES,
                told((*EVERYDAY_USER_SECTIONS, *TURN_SECTIONS), everyday),
                told(CONTEXT_SECTIONS, everyday),
            )
            if everyday_shape(turn)
            else None,
            play=(stable, told(TURN_SECTIONS, played), told(CONTEXT_SECTIONS, played)),
        )


async def _read_prompt_inputs(
    settings: Settings, query_text: str | None, window: PromptWindow, turn_plan: TurnPlan | None
) -> SubjectName | None:
    """Read off the event loop, in the SymPy pool: the readers behind it parse with SymPy.

    Each request of a multi-part message is read too: its own layout asks its subject.
    """
    parts = turn_plan.texts() if turn_plan is not None and turn_plan.multi else ()
    return await read_off_loop(
        read_prompt_inputs,
        query_text,
        role_content_dicts(window.exchange),
        parts,
        timeout=settings.subject_read_timeout_seconds,
    )


def _fill_stats(
    stats: PromptStats | None,
    recalled: int,
    memory_hints: list[str],
    chat: Chat | None,
    window: PromptWindow,
) -> int:
    """What the prompt drew on, for the turn's ``done`` and its post-turn jobs; returns how
    many of the chat's first messages its summary stands for (0 with none), which the
    summary's lead says."""
    summarized = (chat.summary_message_count or 0) if chat and chat.summary else 0
    if stats is None:
        return summarized
    stats.recalled = recalled
    stats.memory_hints = memory_hints
    stats.history_size = window.history_size
    if summarized > 0:
        stats.context_summarized = summarized
    return summarized


async def _memory_asks(
    user: User,
    chat_id: UUID,
    settings: Settings,
    query_text: str | None,
    recent_messages: list[Any] | None,
) -> tuple[bool, ChatMemoryDone | None]:
    """Whether saving is paused (spend cap) on a turn that asks to save, with memory on; and
    what a forget or remember did, done before memory is read, so the read no longer
    holds a forgotten fact and the reply is told what was removed (``memory_done_note``)."""
    done = await apply_memory_command(
        user, settings, query_text, chat_id=chat_id, recent_messages=recent_messages
    )
    paused = memory_switch_on(user) and await memory_saving_paused(settings, query_text)
    return bool(paused), done


async def _turn_context(
    user: User,
    chat_id: UUID,
    settings: Settings,
    plan: _ContextPlan,
    *,
    chat: Chat | None,
    query_text: str | None,
    client_timezone: str | None,
    recent_messages: list[Any] | None,
    omit_message_ids: set[UUID] | None,
    current_user_message_id: UUID | None,
    prior_count: int | None,
) -> tuple[PromptContextBlocks, PromptWindow, tuple[str, ...]]:
    """What the turn's prompt reads, as its plan says: the context blocks (memory, files,
    to-dos and the recent rows), then the history window and the chat's practice cards."""
    blocks = await _load_context_blocks(
        user,
        chat_id,
        settings,
        chat=chat,
        query_text=query_text,
        recent_limit=settings.recent_message_window,
        slim_context=plan.slim,
        load_memory=plan.load_memory,
        memory_scope=plan.memory_scope,
        client_timezone=client_timezone,
        history_rag=plan.history_rag,
        recent_messages=recent_messages,
    )
    window, asked_practice = await _window_and_practice(
        chat_id,
        blocks.chat,
        blocks.recent_all,
        settings,
        query_text=query_text,
        omit_message_ids=omit_message_ids,
        current_user_message_id=current_user_message_id,
        prior_count=prior_count if recent_messages is not None else None,
    )
    return blocks, window, asked_practice


async def build_prompt_messages(
    user: User,
    chat_id: UUID,
    settings: Settings,
    *,
    summary: str | None = None,
    chat: Chat | None = None,
    stats: PromptStats | None = None,
    query_text: str | None = None,
    minimal_personal_context: bool = False,
    lightweight: bool = False,
    rich_context: bool = True,
    advice_memory: bool = False,
    client_timezone: str | None = None,
    prompt_location: str | None = None,
    omit_message_ids: set[UUID] | None = None,
    probe_attachment_rag: bool = True,
    recent_messages: list[Any] | None = None,
    current_user_message_id: UUID | None = None,
    prior_count: int | None = None,
    turn_plan: TurnPlan | None = None,
    holds_attachment: bool = False,
) -> list[dict[str, str]]:
    """Assemble system + recent messages for a chat turn. Context loads in short-lived
    sessions, so embeds cannot pin a caller connection across the concurrent gather.
    ``STABLE_SECTIONS`` (the same every turn for this user) and ``TURN_SECTIONS`` (this kind
    of turn's rules, profile, summary) open it, then the history (``prompt_window``), then
    ``CONTEXT_SECTIONS`` (clock, memory, files, schedule) before the user turn: a turn's
    prefix through its history repeats the last one's for the provider's cache.
    ``turn_plan``: the message's separate requests, when more than one (``turn_prep.intents``).
    ``stats``, when given, is filled with what the prompt drew on."""
    plan = await _context_plan(
        user,
        chat_id,
        settings,
        query_text=query_text,
        minimal_personal_context=minimal_personal_context,
        lightweight=lightweight,
        rich_context=rich_context,
        advice_memory=advice_memory,
        probe_attachment_rag=probe_attachment_rag,
    )
    paused, memory_done = await _memory_asks(user, chat_id, settings, query_text, recent_messages)
    blocks, window, asked_practice = await _turn_context(
        user,
        chat_id,
        settings,
        plan,
        chat=chat,
        query_text=query_text,
        client_timezone=client_timezone,
        recent_messages=recent_messages,
        omit_message_ids=omit_message_ids,
        current_user_message_id=current_user_message_id,
        prior_count=prior_count,
    )
    followup = await _read_prompt_inputs(settings, query_text, window, turn_plan)
    turn = PromptTurn(
        user=user,
        settings=settings,
        query_text=query_text,
        local_tz=time_context_service.effective_timezone(user.timezone, client_timezone),
        lightweight=lightweight,
        slim=plan.slim,
        recall_memory=plan.load_memory or plan.recalls_shared_past,
        advice_memory=advice_memory,
        minimal_personal_context=minimal_personal_context or blocks.about_self,
        prompt_location=prompt_location,
        summary=summary,
        memory_block=blocks.memory_block,
        attachment_rag_block=blocks.attachment_rag_block,
        todos_section=blocks.todos_section,
        chat_history_rag_block=await _history_rag_block(
            settings,
            user,
            query_text,
            vector=blocks.history_rag_query_vec if plan.history_rag or blocks.about_self else None,
            exclude_message_ids=window.message_ids | (omit_message_ids or set()),
            chat_id=chat_id,
            client_timezone=client_timezone,
        ),
        exchange=window.exchange,
        followup=followup,
        plan=turn_plan,
        memory_status=blocks.memory_status,
        memory_whole=blocks.memory_whole,
        memory_paused=paused,
        memory_done=memory_done,
        recalls_shared_past=plan.recalls_shared_past,
        holds_attachment=holds_attachment,
        asked_practice=asked_practice,
        summarized=_fill_stats(stats, blocks.recalled, blocks.memory_hints, blocks.chat, window),
    )
    return _assemble(turn, window, math_followup=followup == "math", stats=stats)
