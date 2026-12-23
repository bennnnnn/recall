"""A chat turn from the transports' side: a new message, or a regenerated reply.

Each turn holds its prepare lock and quota (``turn_resources``), reads what it needs
(``turn_load``), may be answered by a photo or a picture (``turn_intercepts``), and otherwise
streams through ``stream_pipeline``. ``turn_resources`` keeps the prepare lock alive on its own
task, so a Redis blip never cuts a stream or skips its save. ``deps`` is what a turn uses
outside the chat module (``turn_deps``); the transports pass ``default_deps()``.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack
from uuid import UUID

from redis.asyncio import Redis

from app.core import readings
from app.core.config import Settings
from app.core.readings import LIVE_READ, keep_for_turn
from app.exceptions import ChatNotFoundError, QuotaExceededError
from app.gateways.mcp.base import TavilyBudget
from app.models.orm import Attachment, Chat, User
from app.modules.account import profile as profile_service
from app.modules.attachments.markers import image_attachment_ids_from_text
from app.modules.billing import plan as plan_service
from app.modules.chat import shown_pictures
from app.modules.chat.chart_turn import start_chart
from app.modules.chat.client_message import regenerating_missing_reply
from app.modules.chat.decision import turn_decision
from app.modules.chat.decision.forget_read import start_forget_read
from app.modules.chat.decision.posed_read import start_posed_read, stop_posed_read
from app.modules.chat.decision.self_read import start_self_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.figure_turn import start_figure
from app.modules.chat.formal_turn import start_formal
from app.modules.chat.model_routing.thinking import thinking_level
from app.modules.chat.post_turn import SavedTurn, enqueue_picture_title
from app.modules.chat.title_turns import first_title_due
from app.modules.chat.transport.stream_pipeline import stream_and_finalize, title_wait_for_exchange
from app.modules.chat.transport.stream_status import StreamReasoningFn, StreamStatusFn
from app.modules.chat.transport.turn_stops import (
    end_new_turn,
    reads_stopped_on_error,
    stop_pictures,
)
from app.modules.chat.turn_deps import ChatTurnDeps
from app.modules.chat.turn_intercepts import (
    intercept_new_turn,
    intercept_regenerate,
    may_paint,
    regenerate_may_paint,
    start_reply_picture,
)
from app.modules.chat.turn_load import NewTurn, RegenerateTurn, load_new_turn, load_regenerate_turn
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import (
    StreamContext,
    TurnRequest,
    build_stream_prompt_context,
    count_images,
    load_attachment_rows,
    prepare_chat_turn,
    stream_context_from_bundle,
    vision_reserve_tokens,
)
from app.modules.chat.turn_prep.regenerate_vision import inject_regenerated_image_content
from app.modules.chat.turn_resources import (
    TurnResources,
    keep_message_for_scans,
    top_up_reserve_for_prompt,
    turn_resources,
    wrap_stream_status,
)
from app.modules.chat.turn_timing import TurnTimingTracker
from app.modules.chat.turn_trace import traced_turn
from app.modules.images.reply_picture import ReplyPicture
from app.modules.memory.switch import memory_switch_on
from app.services.prompt_safety import content_has_attachment_marker
from app.services.quota import quota_exceeded_message
from app.services.subject_scan import scan_problem_unseen
from app.services.time import time_context as time_context_service

logger = logging.getLogger(__name__)


async def _reserve_new_turn(
    deps: ChatTurnDeps,
    res: TurnResources,
    settings: Settings,
    turn: NewTurn,
    *,
    content: str,
    attachment_ids: list[UUID] | None,
) -> list[Attachment] | None:
    """The soft quota check; a borrowed reservation is already made. Returns the attached
    rows it read to count the images, which the turn then reads its files from."""
    if res.reserved_tokens > 0:
        return None
    rows: list[Attachment] | None = None
    if attachment_ids:
        async with deps.session_factory() as session:
            rows = await load_attachment_rows(session, turn.user.id, attachment_ids)
    vision_extra = vision_reserve_tokens(settings, count_images(rows or []))
    await res.reserve(
        user=turn.user,
        content=content,
        model=turn.model,
        settings=settings,
        daily_limit=turn.daily_limit,
        vision_extra=vision_extra,
        max_output=settings.max_output_tokens,
    )
    # A PDF it sends may be OCR'd under its message: kept from here (Free).
    keep_message_for_scans(res, rows or [], turn.user, settings)
    return rows


def _attach_reads(
    ctx: StreamContext,
    settings: Settings,
    live_read: asyncio.Task[TurnDecision | None] | None,
    misses: set[str],
    search_budget: TavilyBudget | None,
) -> None:
    """The turn's read, its one search budget and what the intercepts missed, on the
    context; the picture a maths question asks to see starts here, beside the reply
    (``chat.figure_turn``). A spoken turn (``spoken_turn``) gets no steps card: a voice
    cannot say one (its voice note rides in each call's user line, ``stream_paths``)."""
    if settings.spoken_turn:
        ctx.steps_open = False
    ctx.search_budget = search_budget
    ctx.live_read = live_read
    ctx.photo_missed = "photo" in misses
    ctx.picture_declined = "image" in misses
    ctx.figure = start_figure(settings, ctx)
    ctx.chart = start_chart(settings, ctx)
    ctx.formal = start_formal(settings, ctx)


async def _refuse_a_spent_day(
    deps: ChatTurnDeps,
    settings: Settings,
    res: TurnResources,
    turn: NewTurn,
    content: str,
    attachment_ids: list[UUID] | None,
) -> None:
    """At the day's message cap, or with the day's tokens spent, only a painted picture can
    answer a turn (it takes neither); any other is refused here, before the turn's paid
    reads start. They used to start first, so an at-cap send waited on them and the server
    paid for a turn it then refused (audit and security review, 2026-11-25). A picture's own
    words leave it to the intercept, as before."""
    if await res.turn_left(turn.user, settings, turn.daily_limit):
        return
    if not attachment_ids and may_paint(
        deps,
        settings,
        user=turn.user,
        content=content,
        recent=turn.recent,
        revisions=turn.prior_count > 0,
    ):
        return
    raise QuotaExceededError(quota_exceeded_message(turn.user))


async def _refuse_a_spent_regenerate(
    deps: ChatTurnDeps, settings: Settings, res: TurnResources, turn: RegenerateTurn
) -> None:
    """A regenerate at the cap, as a new turn (``_refuse_a_spent_day``): only a painted
    picture, the reply redone or the line's words, may still answer it."""
    if await res.turn_left(
        turn.user, settings, deps.quota.daily_limit_for_user(turn.user, settings)
    ):
        return
    if regenerate_may_paint(
        deps,
        settings,
        user=turn.user,
        content=turn.content,
        recent=turn.before_line,
        backup=turn.backup,
    ):
        return
    raise QuotaExceededError(quota_exceeded_message(turn.user))


async def _reserve_regenerate(
    res: TurnResources, settings: Settings, turn: RegenerateTurn, model_alias: str | None
) -> tuple[list[UUID], str]:
    """The line's photos and the model that reads them, with the turn's message and tokens
    reserved for that model."""
    current_image_ids, model = _regenerate_images(turn, settings, model_alias)
    await res.reserve(
        user=turn.user,
        content=turn.content,
        model=model,
        settings=settings,
        max_output=settings.max_output_tokens,
        vision_extra=vision_reserve_tokens(settings, len(current_image_ids)),
    )
    return current_image_ids, model


def _regenerate_images(
    turn: RegenerateTurn, settings: Settings, model_alias: str | None
) -> tuple[list[UUID], str]:
    """The photos the message being answered again carries, and the model that reads them.

    Persisted image markers identify the current input on regeneration; unlike a new
    send, this path does not run prepare_chat_turn.
    """
    image_ids = image_attachment_ids_from_text(turn.content) if settings.attachments_enabled else []
    if not image_ids:
        return image_ids, turn.model
    # A model the plan no longer includes is Auto, as the turn routed it.
    explicit = plan_service.is_explicit_pick(
        plan_service.pick_for_plan(turn.user, model_alias, settings)
    )
    return image_ids, plan_service.image_turn_model(
        turn.user, settings, turn.model, explicit=explicit
    )


def _turn_settings(
    settings: Settings,
    turn: NewTurn | RegenerateTurn,
    client_timezone: str | None,
    content: str = "",
    attached: bool = False,
) -> tuple[Settings, asyncio.Task[TurnDecision | None] | None]:
    """The user's own switches (web search off) narrow the server's for this turn, and
    the turn's read starts under them as early as the turn allows, beside the intercepts and
    the prep: how to handle the message, live facts included (``chat.decision.turn_decision``), in the
    user's own day (``client_timezone``, else their profile's). An intercepted turn stops both
    reads once the intercept has answered (the live read in ``turn_intercepts``, the follow-up
    read with ``stop_posed_read``). ``content``: a new turn's line; a line answered again is
    its turn's own, read against the chat before it, its photo in its markers (``attached``).

    A line answered again is read the same way: left to the reply's model alone, GPT-6
    Luna with its thinking raised searched a textbook physics problem (2026-11-09). A short
    line's follow-up read starts here too (``posed_read.start_posed_read``)."""
    user = turn.user
    if isinstance(turn, RegenerateTurn):
        content, recent = turn.content, turn.before_line
    else:
        recent = turn.recent
    settings = profile_service.settings_for_user(settings, user)
    start_posed_read(settings, content, recent)
    # What each picture shown so far was, for the read and the prompt (``shown_pictures``).
    pictures = shown_pictures.start_labels(user.id, recent)
    read = turn_decision.start_turn_decision(
        settings,
        content,
        recent=recent,
        pictures=pictures,
        problem_unseen=scan_problem_unseen(content),
        attached=attached or content_has_attachment_marker(content),
        timezone=time_context_service.effective_timezone(user.timezone, client_timezone),
    )
    # The prep asks it whether this turn's figure will be drawn (``figure_turn.will_draw``).
    keep_for_turn(LIVE_READ, read)
    # Whether the line asks what Recall knows about them (the memory read takes every fact),
    # and, naming a removal, whether it asks to forget something (done before the reply).
    earlier, memory_on = turn_decision.earlier_turns(recent), memory_switch_on(user)
    start_self_read(settings, content, earlier=earlier, memory_on=memory_on)
    start_forget_read(settings, content, earlier=earlier, memory_on=memory_on)
    return settings, read


def _begin_turn(
    on_status: StreamStatusFn | None,
) -> tuple[TurnTimingTracker, StreamStatusFn | None]:
    """A turn's start, new or answered again: its readings begun, its clock started at
    ``turn_start``, and its status emitter timed by that clock."""
    readings.begin_turn()
    timing = TurnTimingTracker()
    timing.mark_phase("turn_start")
    return timing, wrap_stream_status(timing, on_status)


@traced_turn("new")
async def stream_chat_response(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    content: str,
    model_alias: str | None = None,
    attachment_ids: list[UUID] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    outcome: TurnOutcome | None = None,
    client_timezone: str | None = None,
    client_location: str | None = None,
    client_latitude: float | None = None,
    client_longitude: float | None = None,
    on_status: StreamStatusFn | None = None,
    on_reasoning: StreamReasoningFn | None = None,
    user: User | None = None,
    user_generation: str | None = None,
    chat: Chat | None = None,
    skip_usage_seed: bool = False,
    resources: TurnResources | None = None,
) -> AsyncIterator[str]:
    """``user``: the transport's current copy of the user, if any; ``user_generation``: the
    generation it read (``core/user_cache``), under which a row read instead is kept."""
    content = content.strip()
    if not content and not attachment_ids:
        raise ChatNotFoundError("Message cannot be empty.")
    timing, status = _begin_turn(on_status)

    async with turn_resources(
        deps, redis, user_id=user_id, chat_id=chat_id, borrowed=resources
    ) as res:
        turn = await load_new_turn(
            deps,
            redis,
            settings,
            timing,
            user_id=user_id,
            chat_id=chat_id,
            content=content,
            model_alias=model_alias,
            user=user,
            user_generation=user_generation,
            chat=chat,
            skip_usage_seed=skip_usage_seed,
        )
        await _refuse_a_spent_day(deps, settings, res, turn, content, attachment_ids)
        attached = bool(attachment_ids)
        settings, live_read = _turn_settings(settings, turn, client_timezone, content, attached)
        misses: set[str] = set()
        with reads_stopped_on_error(live_read):
            if not attachment_ids and await _new_turn_intercepted(
                deps, settings, turn, chat_id, content, outcome, misses, status, live_read, res
            ):
                return
            timing.mark_phase("image_gen")
            rows = await _reserve_new_turn(
                deps, res, settings, turn, content=content, attachment_ids=attachment_ids
            )
            budget = res.search_budget(settings, turn.user)
            ctx = await _new_turn_context(
                redis,
                settings,
                res,
                turn,
                timing,
                user_id=user_id,
                chat_id=chat_id,
                content=content,
                model_alias=model_alias,
                attachment_ids=attachment_ids,
                attachment_rows=rows,
                search_budget=budget,
                on_status=status,
                outcome=outcome,
                client_timezone=client_timezone,
                client_location=client_location,
                client_latitude=client_latitude,
                client_longitude=client_longitude,
            )
        try:
            _attach_reads(ctx, settings, live_read, misses, budget)
            ctx.reply_picture = _start_picture(deps, settings, ctx, turn.user, content, live_read)
            await _top_up(res, settings, ctx, turn.daily_limit, live_read)
            async for token in stream_and_finalize(
                deps,
                redis,
                settings,
                ctx,
                should_cancel=should_cancel,
                outcome=outcome,
                on_status=status,
                on_reasoning=on_reasoning,
                resources=res,
            ):
                yield token
        finally:
            await end_new_turn(ctx, chat_id)


async def _new_turn_context(
    redis: Redis,
    settings: Settings,
    res: TurnResources,
    turn: NewTurn,
    timing: TurnTimingTracker,
    *,
    user_id: UUID,
    chat_id: UUID,
    content: str,
    model_alias: str | None,
    attachment_ids: list[UUID] | None,
    attachment_rows: list[Attachment] | None,
    search_budget: TavilyBudget,
    on_status: StreamStatusFn | None,
    outcome: TurnOutcome | None,
    client_timezone: str | None,
    client_location: str | None,
    client_latitude: float | None,
    client_longitude: float | None,
) -> StreamContext:
    """A new turn's prompt context, built under its reservation (``prepare_chat_turn``)."""
    return await prepare_chat_turn(
        user_id=user_id,
        chat_id=chat_id,
        content=content,
        model_alias=plan_service.pick_for_plan(turn.user, model_alias, settings),
        settings=settings,
        redis=redis,
        reserved_tokens=res.reserved_tokens,
        attachment_ids=attachment_ids or [],
        attachment_rows=attachment_rows,
        client_timezone=client_timezone,
        client_location=client_location,
        client_latitude=client_latitude,
        client_longitude=client_longitude,
        on_status=on_status,
        user=turn.user,
        timing=timing,
        chat=turn.chat,
        turn_mode=turn.turn_mode,
        prior_count=turn.prior_count,
        recent_messages=turn.recent,
        resolved_model=turn.model,
        on_user_saved=outcome.mark_user_message_saved if outcome is not None else None,
        unhealthy=turn.unhealthy,
        half_open=turn.half_open,
        search_budget=search_budget,
    )


async def _new_turn_intercepted(
    deps: ChatTurnDeps,
    settings: Settings,
    turn: NewTurn,
    chat_id: UUID,
    content: str,
    outcome: TurnOutcome | None,
    misses: set[str],
    status: StreamStatusFn | None,
    read: asyncio.Task[TurnDecision | None] | None,
    res: TurnResources,
) -> bool:
    """A photo or a picture answered the new turn (``turn_intercepts``): no model reply, so
    nothing asks the follow-up read and no reply's reservation is held."""
    handled = await intercept_new_turn(
        deps,
        settings,
        user=turn.user,
        chat_id=chat_id,
        content=content,
        outcome=outcome,
        recent_messages=turn.recent,
        prior_count=turn.prior_count,
        misses=misses,
        on_status=status,
        read=read,
    )
    if handled:
        stop_posed_read()
        await res.refund()
        # Intercepted pictures skip stream_and_finalize, but the saved
        # exchange still queues the same title job as a text reply.
        if outcome is not None:
            outcome.title_wait = await title_wait_for_exchange(
                res.redis,
                chat_id,
                turn.chat.title,
                first_title_due(turn.chat.title, turn.recent),
                content,
            )
    return handled


async def _top_up(
    res: TurnResources,
    settings: Settings,
    ctx: StreamContext,
    daily_limit: int,
    live_read: asyncio.Task[TurnDecision | None] | None,
) -> None:
    """The reservation topped up to the prompt's size: refused, the turn's reads stop (the
    caller's ``finally`` stops what began beside the reply)."""
    with reads_stopped_on_error(live_read):
        await top_up_reserve_for_prompt(res, settings=settings, ctx=ctx, daily_limit=daily_limit)


def _start_picture(
    deps: ChatTurnDeps,
    settings: Settings,
    ctx: StreamContext,
    user: User,
    content: str,
    read: asyncio.Task[TurnDecision | None] | None,
) -> ReplyPicture | None:
    """A multi-part message's picture, started once the turn's solve is known: a picture the
    solve drew is never painted (``drawn_picture.app_draws``)."""
    return start_reply_picture(
        deps,
        settings,
        user=user,
        chat_id=ctx.chat_id,
        content=content,
        read=read,
        verified=ctx.verified_subject,
    )


async def _regenerate_intercepted(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    turn: RegenerateTurn,
    chat_id: UUID,
    outcome: TurnOutcome,
    *,
    misses: set[str],
    status: StreamStatusFn | None,
    read: asyncio.Task[TurnDecision | None] | None,
) -> bool:
    """A photo or a picture answered again, read with the chat before the line: no model
    reply, so nothing asks the follow-up read."""
    handled = await intercept_regenerate(
        deps,
        settings,
        user=turn.user,
        chat_id=chat_id,
        content=turn.content,
        backup=turn.backup,
        outcome=outcome,
        misses=misses,
        on_status=status,
        read=read,
        recent_messages=turn.before_line,
    )
    if handled:
        stop_posed_read()
        # A regenerated picture bypasses finish_turn. Queue just its
        # title after the replacement has committed.
        due = first_title_due(turn.chat.title, turn.before_line)
        wait = await title_wait_for_exchange(redis, chat_id, turn.chat.title, due, turn.content)
        if wait and outcome.message_id:
            saved = SavedTurn(
                user_id=turn.user.id,
                chat_id=chat_id,
                user=turn.user,
                user_message=turn.content,
                assistant_text=outcome.final_content or "",
                assistant_message_id=UUID(outcome.message_id),
                prior_count=turn.prior_count,
                run_title=due,
                chat_title=turn.chat.title,
            )
            if await enqueue_picture_title(redis, settings, saved):
                outcome.title_wait = wait
    return handled


async def _regenerate_context(
    redis: Redis,
    settings: Settings,
    res: TurnResources,
    turn: RegenerateTurn,
    timing: TurnTimingTracker,
    *,
    user_id: UUID,
    chat_id: UUID,
    model: str,
    image_ids: list[UUID],
    search_budget: TavilyBudget,
    on_status: StreamStatusFn | None,
    client_timezone: str | None,
    client_location: str | None,
    client_latitude: float | None,
    client_longitude: float | None,
) -> StreamContext:
    """The context of a line answered again: its prompt built afresh, with the photos the
    line carries put back into it, for the reply that replaces the old one."""
    request = TurnRequest(
        user_id=user_id,
        chat_id=chat_id,
        content=turn.content,
        model=model,
        client_timezone=client_timezone,
        client_location=client_location,
        client_latitude=client_latitude,
        client_longitude=client_longitude,
        on_status=on_status,
        user=turn.user,
        chat=turn.chat,
        timing=timing,
        omit_message_ids=turn.omit_message_ids,
        turn_mode=turn.turn_mode,
        has_image_attachment=bool(image_ids),
        recent_messages=turn.recent,
        prior_count=turn.prior_count,
        unhealthy_models=turn.unhealthy,
        half_open_models=turn.half_open,
        search_budget=search_budget,
    )
    bundle = await build_stream_prompt_context(request, settings, redis)
    if image_ids:
        await inject_regenerated_image_content(
            bundle.prompt_messages,
            settings=settings,
            user_id=user_id,
            attachment_ids=image_ids,
        )
    ctx = stream_context_from_bundle(
        bundle,
        user_id=user_id,
        chat_id=chat_id,
        model=model,
        user_message_content=turn.content,
        reserved_tokens=res.reserved_tokens,
        user=turn.user,
        prior_count=turn.prior_count,
        timing=timing,
        # A line answered again names an untitled chat as its first answer would have: "hi",
        # then a question stopped before its reply, then Regenerate.
        run_title=first_title_due(turn.chat.title, turn.before_line),
        regenerate_backup=turn.backup,
        user_message_id=turn.user_message_id,
        # Its model runs whatever its health and thinks a level more; an everyday line the read
        # calls so runs quick instead, thinking off (``decision.regenerate_pace``).
        model_named=True,
        thinking=thinking_level(turn.content, regenerate=True, settings=settings),
        regenerate_quick=None if image_ids else turn.quick_model,
    )
    # The models whose breaker is open, as a new turn's (``turn_prep.prepare``).
    ctx.cooling_models = turn.unhealthy
    ctx.chat_title = turn.chat.title
    return ctx


@traced_turn("regenerate")
async def stream_regenerate_response(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    model_alias: str | None = None,
    should_cancel: Callable[[], bool] | None = None,
    outcome: TurnOutcome | None = None,
    client_timezone: str | None = None,
    client_location: str | None = None,
    client_latitude: float | None = None,
    client_longitude: float | None = None,
    on_status: StreamStatusFn | None = None,
    on_reasoning: StreamReasoningFn | None = None,
) -> AsyncIterator[str]:
    timing, status = _begin_turn(on_status)
    async with (
        turn_resources(deps, redis, user_id=user_id, chat_id=chat_id) as res,
        AsyncExitStack() as scope,
    ):
        turn = await load_regenerate_turn(
            deps, redis, settings, user_id=user_id, chat_id=chat_id, model_alias=model_alias
        )
        outcome = outcome or TurnOutcome()
        if turn.backup is None and turn.client_message_id is not None:
            identity = (user_id, chat_id, turn.client_message_id)
            await scope.enter_async_context(regenerating_missing_reply(redis, identity, outcome))
        outcome.mark_user_message_saved()  # The message answered again just loaded.
        await _refuse_a_spent_regenerate(deps, settings, res, turn)
        settings, live_read = _turn_settings(settings, turn, client_timezone)
        misses: set[str] = set()
        with reads_stopped_on_error(live_read):
            if await _regenerate_intercepted(
                deps,
                redis,
                settings,
                turn,
                chat_id,
                outcome,
                misses=misses,
                status=status,
                read=live_read,
            ):
                return
            current_image_ids, model = await _reserve_regenerate(res, settings, turn, model_alias)
            budget = res.search_budget(settings, turn.user)
            ctx = await _regenerate_context(
                redis,
                settings,
                res,
                turn,
                timing,
                user_id=user_id,
                chat_id=chat_id,
                model=model,
                image_ids=current_image_ids,
                search_budget=budget,
                on_status=status,
                client_timezone=client_timezone,
                client_location=client_location,
                client_latitude=client_latitude,
                client_longitude=client_longitude,
            )
        try:
            _attach_reads(ctx, settings, live_read, misses, budget)
            limit = deps.quota.daily_limit_for_user(turn.user, settings)
            await _top_up(res, settings, ctx, limit, live_read)
            ctx.reply_picture = _start_picture(
                deps, settings, ctx, turn.user, turn.content, live_read
            )
            async for token in stream_and_finalize(
                deps,
                redis,
                settings,
                ctx,
                should_cancel=should_cancel,
                outcome=outcome,
                on_status=status,
                on_reasoning=on_reasoning,
                resources=res,
            ):
                yield token
        finally:
            stop_pictures(ctx)
