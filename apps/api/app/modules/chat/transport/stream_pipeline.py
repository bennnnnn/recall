"""One turn's reply: produce it, finalize it, then register its save and post-turn jobs.

The text comes from ``stream_paths`` (instant reply, tool loop, model stream);
``finalize_passes`` turns it into the reply that persists.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Coroutine
from functools import partial
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

from app.core import shutdown
from app.core.background_tasks import create_background_task
from app.core.config import Settings
from app.core.ids import uuid7
from app.gateways.litellm_gateway import ModelUnavailableError
from app.modules.chat import title_placeholder
from app.modules.chat.asks_turn import write_the_rest
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.instant_by_read import instant_reply_by_read
from app.modules.chat.drawing_turn import write_for_a_picture
from app.modules.chat.finalize.finalize_passes import enrich_final_content
from app.modules.chat.finalize.finalize_registry import (
    mark_pending_finalize,
    register_pending_finalize,
)
from app.modules.chat.follow_up_read import followed_for_questions
from app.modules.chat.late_photo import follow_late_photo
from app.modules.chat.painted_ask import paint_what_the_read_asks
from app.modules.chat.post_turn import SavedTurn, enqueue_picture_title, enqueue_post_turn_jobs
from app.modules.chat.prompt.prompt_inject import conversation_turns
from app.modules.chat.quality import detect_quality_issues
from app.modules.chat.related.related_prompts import schedule_related_prompts
from app.modules.chat.title_event import forget_announced, title_event
from app.modules.chat.title_turns import first_title_due
from app.modules.chat.titles import may_be_placeholder, names_nothing
from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.transport.stream_events import await_ignoring_cancel, clear_task_cancellation
from app.modules.chat.transport.stream_paths import (
    run_instant_reply_path,
    run_llm_token_stream,
    run_tool_loop_path,
)
from app.modules.chat.transport.stream_status import StreamReasoningFn, StreamStatusFn
from app.modules.chat.turn_deps import ChatTurnDeps
from app.modules.chat.turn_load import NewTurn, RegenerateTurn
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext, await_user_message_persist
from app.modules.chat.turn_resources import TurnResources, refund_turn_quota
from app.modules.chat.turn_settle import charge_unsent_reply, finalize_stream_turn_db
from app.modules.chat.turn_trace import emit_turn_trace
from app.modules.images.answer_photo import AnswerPhoto

logger = logging.getLogger(__name__)


def log_background_task_failure(task: asyncio.Task[Any], message: str) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        logger.exception(message, exc_info=exc)


def _prior_window(prompt_messages: Any) -> list[Any]:
    """The conversation before this turn's own user line.

    Tool and web results can follow that line, so the cut is at the last user
    message, not the last message. The system messages before it (the rules, the
    turn's context) are left out: what a "why?" refers to is the exchange itself.
    """
    if not isinstance(prompt_messages, list):
        return []
    for index in range(len(prompt_messages) - 1, -1, -1):
        message = prompt_messages[index]
        if isinstance(message, dict) and message.get("role") == "user":
            return conversation_turns(prompt_messages[:index])
    return []


async def _title_wait(
    redis: Redis, ctx: StreamContext, assistant_text: str
) -> Callable[[Callable[[], bool]], Coroutine[Any, Any, dict[str, Any]]] | None:
    """The title a socket sends after ``done``: the one the turn's topic job writes. That is
    the chat's first exchange with a subject (``run_title``: greetings before it queue no
    job, ``post_turn._topic_job``), or a retitle, when the chat still has a placeholder an
    earlier turn got (``title_placeholder``; post-turn asks again). Small talk waits for none."""
    return await title_wait_for_exchange(
        redis,
        ctx.chat_id,
        ctx.chat_title,
        ctx.run_title,
        ctx.stored_user_message or ctx.user_message_content or assistant_text,
    )


async def picture_wait(
    resources: TurnResources,
    turn: NewTurn,
    chat_id: UUID,
    content: str,
    outcome: TurnOutcome | None,
) -> Callable[[Callable[[], bool]], Coroutine[Any, Any, dict[str, Any]]] | None:
    """A picture can finish its retitle inside the intercept and clear the note."""
    if outcome is None:
        return None
    return await title_wait_for_exchange(
        resources.redis,
        chat_id,
        turn.chat.title,
        first_title_due(turn.chat.title, turn.recent),
        content,
    )


async def intercepted_title(
    redis: Redis,
    settings: Settings,
    turn: NewTurn | RegenerateTurn,
    chat_id: UUID,
    content: str,
    outcome: TurnOutcome,
) -> None:
    """Pictures bypass stream finalization. Only new ones already ran finish_turn."""
    earlier = turn.before_line if isinstance(turn, RegenerateTurn) else turn.recent
    due = first_title_due(turn.chat.title, earlier)
    wait = await title_wait_for_exchange(redis, chat_id, turn.chat.title, due, content)
    if wait is None:
        return
    if isinstance(turn, RegenerateTurn):
        if not outcome.message_id:
            return
        saved = SavedTurn(
            user_id=turn.user.id,
            chat_id=chat_id,
            user=turn.user,
            user_message=content,
            assistant_text=outcome.final_content or "",
            assistant_message_id=UUID(outcome.message_id),
            prior_count=turn.prior_count,
            run_title=due,
            chat_title=turn.chat.title,
        )
        if not await enqueue_picture_title(redis, settings, saved):
            return
    outcome.title_wait = wait


async def title_wait_for_exchange(
    redis: Redis,
    chat_id: UUID,
    chat_title: str | None,
    run_title: bool,
    source: str,
) -> Callable[[Callable[[], bool]], Coroutine[Any, Any, dict[str, Any]]] | None:
    """The same title eligibility and stale-placeholder handling for pictures and text."""
    if not run_title and chat_title is not None and not may_be_placeholder(chat_title):
        return None
    if not source.strip() or names_nothing(source):
        return None
    # A detached creation record can still say untitled after the first
    # subject has fallen outside the recent greeting window.
    placeholder = await title_placeholder.placeholder_title(redis, chat_id)
    if placeholder is None or (chat_title is not None and placeholder != chat_title):
        return partial(title_event, redis, chat_id) if run_title else None
    # The placeholder (Greeting, Photo, File) stays announced for minutes: the wait is for
    # the new title.
    await forget_announced(redis, chat_id)
    return partial(title_event, redis, chat_id)


async def register_and_enqueue_finalize(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    *,
    assistant_text: str,
    usage: dict[str, int],
    outcome: TurnOutcome | None,
) -> None:
    if ctx.assistant_message_id is None:
        ctx.assistant_message_id = uuid7()
    if outcome is not None:
        outcome.resolved_model = ctx.model
        outcome.message_id = str(ctx.assistant_message_id)
        outcome.recalled = ctx.recalled_count
        outcome.memory_hints = list(ctx.memory_hints)
        outcome.context_summarized = ctx.context_summarized
        outcome.title_wait = await _title_wait(redis, ctx, assistant_text)
        # Settings → Response preferences can turn the suggestions, and their model call, off.
        wants_follow_ups = ctx.user is None or ctx.user.follow_up_suggestions_enabled is not False
        outcome.related_task = (
            None
            if not wants_follow_ups
            else schedule_related_prompts(
                redis,
                settings,
                message_id=str(ctx.assistant_message_id),
                question=ctx.user_message_content or "",
                answer=assistant_text,
                prior=_prior_window(ctx.prompt_messages),
                allow_general=not ctx.lightweight_turn and ctx.instant_reply is None,
                completion=outcome.completion,
                chat=(str(ctx.user_id), str(ctx.chat_id)),
                followed=followed_for_questions(ctx),
            )
        )
    await mark_pending_finalize(redis, ctx.chat_id)
    finalize_db_task = create_background_task(
        finalize_stream_turn_db(
            deps, redis, settings, ctx, assistant_text=assistant_text, usage=usage, outcome=outcome
        ),
        name="finalize_stream_turn_db",
    )
    register_pending_finalize(ctx.chat_id, finalize_db_task)
    finalize_db_task.add_done_callback(
        lambda task: log_background_task_failure(task, "Background DB finalization failed")
    )
    # A photo still on its way follows the saved reply; ``done`` says so (``photo_pending``).
    follow_late_photo(deps, ctx, finalize_db_task, outcome)

    async def run_jobs_after_db() -> None:
        try:
            await finalize_db_task
            detect_quality_issues(ctx, assistant_text)
            await enqueue_post_turn_jobs(redis, settings, ctx, assistant_text)
        except Exception:
            logger.exception("Background job enqueue failed")

    jobs_task = create_background_task(run_jobs_after_db(), name="post_turn_jobs")
    jobs_task.add_done_callback(
        lambda task: log_background_task_failure(task, "Background finalization failed")
    )
    if outcome is not None:
        outcome.finalize_task = jobs_task
        outcome.save_task = finalize_db_task
        outcome.finalize_db_task = finalize_db_task


async def finalize_terminal_image_turn(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    outcome: TurnOutcome | None,
) -> None:
    try:
        ctx.assistant_message_id = UUID(ctx.terminal_image_message_id)
    except (ValueError, TypeError):
        logger.warning(
            "terminal_image_message_id not a UUID: %r",
            ctx.terminal_image_message_id,
        )
    assistant_text = ctx.terminal_image_content or ""

    async def slim_finalize() -> None:
        # The picture's row moved the chat up when it was saved (``turn_record``). Its tool
        # rounds counted toward global spend as they ran (``gateways/llm_spend``).
        try:
            await enqueue_post_turn_jobs(redis, settings, ctx, assistant_text)
        except Exception:
            logger.exception("Slim finalize for terminal image failed")

    task = create_background_task(slim_finalize(), name="finalize_terminal_image")
    task.add_done_callback(
        lambda done: log_background_task_failure(done, "Terminal-image finalize failed")
    )
    if outcome is not None:
        outcome.finalize_task = task


async def _refund_turn(
    deps: ChatTurnDeps, redis: Redis, ctx: StreamContext, resources: TurnResources | None
) -> None:
    """Give back the turn's reservation: no model reply is saved for it."""
    if resources is not None:
        await resources.refund()
    else:
        await refund_turn_quota(
            deps,
            redis,
            ctx.user_id,
            ctx.reserved_tokens,
            ctx.message_day,
            token_day=ctx.token_day,
        )


def _is_terminal_image(ctx: StreamContext) -> bool:
    """A tool round generated a picture and saved its reply: the turn streams nothing.

    Only the tool loop sets this, and an instant reply never runs the tool loop.
    """
    return not ctx.instant_reply and bool(
        ctx.terminal_image_content and ctx.terminal_image_message_id
    )


async def _produce_reply(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    *,
    usage: dict[str, int],
    accum: StreamAccum,
    should_cancel: Callable[[], bool] | None,
    outcome: TurnOutcome | None,
    on_status: StreamStatusFn | None,
    on_reasoning: StreamReasoningFn | None,
) -> AsyncIterator[str]:
    """The reply's text: an instant reply, or the tool loop and then the model's stream.

    After the tool loop the turn may have become an instant reply, or a terminal
    picture that yields nothing (``_is_terminal_image``).
    """
    # A verified result the read says answers part of the message, and one asking to see
    # what its card draws none of, give way to the model's reply around the same card.
    await write_the_rest(ctx, settings)
    await write_for_a_picture(ctx, settings)
    await instant_reply_by_read(ctx, settings)
    if ctx.instant_reply:
        ctx.lane_chosen.set()  # no lane to choose: nothing waits on one
        async for token in run_instant_reply_path(ctx, should_cancel=should_cancel, accum=accum):
            yield token
        return
    if ctx.timing is not None:
        ctx.timing.mark_phase("tool_loop_start")
    try:
        await run_tool_loop_path(
            deps,
            redis,
            settings,
            ctx,
            usage=usage,
            on_status=on_status,
            should_cancel=should_cancel,
        )
    finally:
        if ctx.timing is not None:
            ctx.timing.mark_phase("tool_loop_done")
    if _is_terminal_image(ctx) or ctx.instant_reply:
        ctx.lane_chosen.set()  # no lane to choose: nothing waits on one
    if _is_terminal_image(ctx):
        return
    if ctx.instant_reply:
        async for token in run_instant_reply_path(ctx, should_cancel=should_cancel, accum=accum):
            yield token
        return
    # Only a reply still to write takes the read's lane and level.
    await decide_from_the_read(ctx, settings)
    # A painting the read asks for in words the intercept does not read (``painted_ask``).
    await paint_what_the_read_asks(ctx, settings)
    if settings.image_search_enabled and ctx.user is not None and not ctx.no_answer_photo:
        ctx.answer_photo = AnswerPhoto(settings, ctx.user)
    async for token in run_llm_token_stream(
        deps,
        redis,
        settings,
        ctx,
        usage=usage,
        should_cancel=should_cancel,
        outcome=outcome,
        on_reasoning=on_reasoning,
        accum=accum,
        on_status=on_status,
    ):
        yield token


async def _finish_terminal_image_turn(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    *,
    outcome: TurnOutcome | None,
    resources: TurnResources | None,
) -> None:
    """The picture's reply is already saved: report it, refund the turn, run its jobs."""
    if outcome is not None:
        outcome.message_id = ctx.terminal_image_message_id
        outcome.final_content = ctx.terminal_image_content
        outcome.resolved_model = ctx.terminal_image_model or "image-gen-model"
        outcome.title_wait = await _title_wait(redis, ctx, ctx.terminal_image_content or "")
    await _refund_turn(deps, redis, ctx, resources)
    await await_user_message_persist(ctx)
    await finalize_terminal_image_turn(deps, redis, settings, ctx, outcome)


def _describes_its_picture(ctx: StreamContext, accum: StreamAccum) -> bool:
    """A reply that is only its picture's ```draw blocks (held back from the phone) is a
    reply: finalize draws the picture, or says in one line that it could not. "Draw the v-t
    graph" answered with a block alone ended in "That model isn't responding" (Grade 8
    round, t15)."""
    return ctx.drawing is not None and bool(accum.drawings)


# Text a Stop can find still in flight to a phone that drew none of it: about 150 ms of a
# fast model's reply. Up to this much sent, a stop saves and charges nothing.
UNCHARGED_STOP_CHARS = 120


async def _settle_unsaved_stop(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    accum: StreamAccum,
    usage: dict[str, int],
    resources: TurnResources | None,
    outcome: TurnOutcome | None,
) -> None:
    """A Stop whose client says it drew none of the reply. The client's count only cuts
    what saves: what the server itself sent decides the charge. Up to a few tokens in
    flight the turn is given back; past that it is charged as sent, though nothing saves.
    A scripted ``shown_chars: 0`` after a whole reply got the answer and gave back the
    message and its tokens (security review, 2026-11-25)."""
    sent = accum.reply_text()
    if len(sent) <= UNCHARGED_STOP_CHARS:
        await _refund_turn(deps, redis, ctx, resources)
        return

    async def charge() -> None:
        day_usage = await charge_unsent_reply(
            deps, redis, settings, ctx, sent_text=sent, usage=usage
        )
        if outcome is not None:
            outcome.usage = day_usage  # ``done`` carries the counts it took
        if resources is not None:
            resources.mark_settled()

    await await_ignoring_cancel(charge())


async def _settle_reply(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    *,
    usage: dict[str, int],
    accum: StreamAccum,
    should_cancel: Callable[[], bool] | None,
    outcome: TurnOutcome | None,
    resources: TurnResources | None,
    on_status: StreamStatusFn | None = None,
) -> None:
    """Save the streamed reply: finalize its text, then commit it and queue its jobs.

    A reply the user stopped before the client drew any of it saves nothing; a turn that
    produced no text at all is the model's failure.
    """
    if accum.was_cancelled and shutdown.stopping():
        accum.mark_server_stop()
    user_stopped = accum.completion == "user_stop"
    # The charge is what the server sent, never what the client says it drew: each stream
    # settled its own bill into ``usage`` as it closed (``llm_spend.settle_stream_attempt``).
    # An instant reply's text came from no model: it costs what the calls before it billed
    # (a tool round), else nothing, on a Stop too (``finalize_text.record_instant_usage``).
    if ctx.instant_reply:
        usage.setdefault("input", 0)
        usage.setdefault("output", 0)
    assistant_text = accum.reply_text(outcome.client_shown_chars if outcome else None)
    if not assistant_text and user_stopped:
        # Stopped before the client drew any of it: nothing is saved, and a regenerate
        # keeps the answer it was replacing (as a stop before the first token does).
        if outcome is not None:
            outcome.completion = accum.completion
        await _settle_unsaved_stop(deps, redis, settings, ctx, accum, usage, resources, outcome)
        return
    if not assistant_text and not _describes_its_picture(ctx, accum):
        raise ModelUnavailableError.for_alias(ctx.model)
    if outcome is not None and accum.completion != "complete":
        outcome.completion = accum.completion
    if ctx.drawing is not None:
        # The reply's ```draw blocks, kept out of what the phone was sent (``draw_stream``).
        ctx.drawing.descriptions = [body for _at, body in accum.drawings]
    ctx.worked_language = accum.worked_language
    ctx.worked_layouts = accum.worked_layouts

    async def persist_reply() -> None:
        final_text = await enrich_final_content(
            deps,
            settings,
            ctx,
            assistant_text=assistant_text,
            usage=usage,
            outcome=outcome,
            was_cancelled=accum.was_cancelled,
            should_cancel=should_cancel,
            user_stopped=user_stopped,
            replace_streamed_text=accum.needs_final_content,
            on_status=on_status,
        )
        drop_photo = should_cancel is not None and should_cancel()
        try:
            await await_user_message_persist(ctx)
        except BaseException:
            drop_photo = True
            raise
        finally:
            # A Stop after the text, or no reply to save, drops a photo still on its way, as
            # a Stop drops one the reply waits for (``attach_answer_photo``).
            if drop_photo and ctx.answer_photo is not None:
                ctx.answer_photo.cancel()
        await register_and_enqueue_finalize(
            deps,
            redis,
            settings,
            ctx,
            assistant_text=final_text,
            usage=usage,
            outcome=outcome,
        )
        if resources is not None:
            # finalize_stream_turn_db settles ctx.reserved_tokens from here.
            resources.mark_settled()

    # Once the model stream has ended the reply is saved, whatever cancels
    # this task: a Stop during the finalize passes (photo, SymPy, reminder
    # write), the provider-socket close a Stop causes, or a server stop.
    # The save runs on its own task so no cancel can drop it.
    await await_ignoring_cancel(persist_reply())


async def _close_turn(
    ctx: StreamContext, outcome: TurnOutcome | None, failure: BaseException | None
) -> None:
    """Whatever happened: the user's row has saved (or failed loudly), and the turn's
    timing and its trace are logged (the trace even when a second cancel ends the wait)."""
    try:
        if ctx.user_message_persist is not None:
            try:
                await await_user_message_persist(ctx)
            except Exception:
                logger.exception(
                    "User message persist failed chat_id=%s",
                    ctx.chat_id,
                )
        if ctx.timing is not None:
            ctx.timing.log_summary(
                user_id=ctx.user_id,
                chat_id=ctx.chat_id,
                model=ctx.model,
                lightweight=ctx.lightweight_turn,
                content_chars=len(ctx.user_message_content or ""),
            )
    finally:
        emit_turn_trace(ctx, outcome=outcome, failure=failure)


async def stream_and_finalize(
    deps: ChatTurnDeps,
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    *,
    should_cancel: Callable[[], bool] | None,
    outcome: TurnOutcome | None = None,
    on_status: StreamStatusFn | None = None,
    on_reasoning: StreamReasoningFn | None = None,
    resources: TurnResources | None = None,
) -> AsyncIterator[str]:
    """Stream the turn's reply, then save it; a Stop or a provider failure mid-reply
    still saves the part already streamed."""
    usage: dict[str, int] = {}
    accum = StreamAccum()
    failure: BaseException | None = None
    try:
        try:
            async for token in _produce_reply(
                deps,
                redis,
                settings,
                ctx,
                usage=usage,
                accum=accum,
                should_cancel=should_cancel,
                outcome=outcome,
                on_status=on_status,
                on_reasoning=on_reasoning,
            ):
                yield token
        except asyncio.CancelledError:
            if not accum.parts:
                raise
            clear_task_cancellation()
            accum.mark_user_stop()
            logger.info(
                "Hard cancel with partial reply; finalizing chat_id=%s parts=%d",
                ctx.chat_id,
                len(accum.parts),
            )
        except ModelUnavailableError:
            if not accum.parts:
                raise
            accum.mark_interrupted()
            logger.info(
                "Provider fail with partial reply; finalizing chat_id=%s parts=%d",
                ctx.chat_id,
                len(accum.parts),
            )
        if _is_terminal_image(ctx):
            await _finish_terminal_image_turn(
                deps, redis, settings, ctx, outcome=outcome, resources=resources
            )
            return
        await _settle_reply(
            deps,
            redis,
            settings,
            ctx,
            usage=usage,
            accum=accum,
            should_cancel=should_cancel,
            outcome=outcome,
            resources=resources,
            on_status=on_status,
        )
    except BaseException as exc:
        failure = exc
        raise
    finally:
        await _close_turn(ctx, outcome, failure)
