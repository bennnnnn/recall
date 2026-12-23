"""What a saved turn sets off: the durable post-turn jobs (``core/jobs``).

Title, memory, lesson progress, compression and indexing are best-effort background
work: enqueued after the reply commits, never on the stream's path. A typed turn
commits in ``turn_settle``; a picture, a photo lookup or a voice turn commits through
``turn_record`` and sets off the same jobs (code-health audit ARCH-08).
``POST_TURN_JOBS`` is the list, in order: each entry reads the ``FinishedTurn`` and
returns the jobs it wants (none or one). A turn's documents are not here: they are
queued for indexing as soon as the user's message commits (``turn_prep/persist.py``).
"""

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

from app.core import jobs
from app.core.background_tasks import create_background_task
from app.core.config import Settings
from app.core.log_text import log_safe
from app.models.orm import Message, User
from app.modules.chat import title_placeholder
from app.modules.chat.context_window import FoldRule, estimate_tokens, total_tokens
from app.modules.chat.title_turns import first_title_due_in_chat
from app.modules.chat.titles import (
    may_be_placeholder,
    names_nothing,
    title_job_key,
    title_job_payload,
)
from app.modules.chat.turn_prep import StreamContext
from app.modules.memory import (
    memory_extract_user_text,
    memory_extraction_due,
)
from app.modules.memory.switch import memory_switch_on
from app.modules.turn_reading.lesson_flow import lesson_step
from app.services import quota as quota_service
from app.services.text.text_normalize import cap_text_head_tail

logger = logging.getLogger(__name__)

# Memory extraction only needs recent head+tail; keep the job payload bounded.
_MEMORY_TRANSCRIPT_MAX_CHARS = 4000


@dataclass(frozen=True)
class PostTurnJob:
    """One durable job a finished turn enqueues (``core/jobs``)."""

    name: str
    payload: dict[str, str]
    # Delivery is at least once: the key keeps a redelivered job from applying
    # its side effects twice (duplicate todos, etc.).
    dedupe_key: str | None


@dataclass(frozen=True)
class SavedTurn:
    """A committed turn as its jobs read it, whichever path saved it."""

    user_id: UUID
    chat_id: UUID
    # The account as the turn read it; None when the turn did not load it.
    user: User | None
    user_message: str
    assistant_text: str
    assistant_message_id: UUID | None
    # Messages in the chat before this turn.
    prior_count: int
    # This turn's exchange names the chat: its first with a subject, however many greetings
    # came before (``title_turns.first_title_due``).
    run_title: bool
    # A quiz answer reads nothing new about the user.
    skip_memory_jobs: bool = False
    # The chat's last messages as the turn read them, its user's message last
    # (``StreamContext.recent_messages``). None when the turn did not read them, or
    # replaced a reply (a regenerate): the rows saved then are not these plus the reply.
    window: Sequence[Any] | None = None
    # Messages and tokens after the summary's edge as the prompt carried them, this turn's
    # line included (``StreamContext.history_size``); None when it did not carry them all.
    history_size: tuple[int, int] | None = None
    # The user's message as its row keeps it (``StreamContext.stored_user_message``):
    # the title's, which reads a photo's marker. None: ``user_message`` is that already.
    title_message: str | None = None
    # The row of ``user_message``; None when the path that saved it did not say.
    user_message_id: UUID | None = None
    # The chat's title as the turn loaded it; None when the path did not load it.
    chat_title: str | None = None

    @classmethod
    def from_context(cls, ctx: StreamContext, assistant_text: str) -> "SavedTurn":
        return cls(
            user_id=ctx.user_id,
            chat_id=ctx.chat_id,
            user=ctx.user,
            user_message=ctx.user_message_content,
            assistant_text=assistant_text,
            assistant_message_id=ctx.assistant_message_id,
            prior_count=ctx.prior_count,
            run_title=ctx.run_title,
            skip_memory_jobs=ctx.skip_memory_jobs,
            window=None if ctx.regenerate_backup is not None else ctx.recent_messages,
            history_size=ctx.history_size,
            title_message=ctx.stored_user_message,
            user_message_id=ctx.user_message_id,
            chat_title=ctx.chat_title,
        )


@dataclass(frozen=True)
class FinishedTurn:
    """What the post-turn jobs read about the turn they follow."""

    settings: Settings
    saved: SavedTurn
    # The user line only (stripped): assistant restatements and attachment OCR
    # must not become durable memories.
    memory_user_text: str
    # The assistant message id, or the turn's place in the chat before one exists.
    turn_key: str
    # Jobs that call a model wait while the global spend cap is reached.
    spend_capped: bool
    # The chat's title, made from a turn with nothing to name, that this turn may replace
    # (``title_placeholder``); None for every other chat.
    title_placeholder: str | None = None


async def _memory_job(turn: FinishedTurn) -> list[PostTurnJob]:
    saved, settings = turn.saved, turn.settings
    memory_transcript = f"User: {turn.memory_user_text}" if turn.memory_user_text else ""
    should_extract_memory = memory_extraction_due(
        turn.memory_user_text,
        turn_number=(saved.prior_count + 2) // 2,
        every_n_turns=settings.memory_extract_every_n_turns,
    )
    if (
        turn.spend_capped
        or saved.skip_memory_jobs
        or not should_extract_memory
        or saved.user is None
        or not memory_switch_on(saved.user)
        or not memory_transcript
    ):
        return []
    payload = {
        "user_id": str(saved.user_id),
        "chat_id": str(saved.chat_id),
        "transcript": cap_text_head_tail(memory_transcript, _MEMORY_TRANSCRIPT_MAX_CHARS),
        "assistant_message_id": turn.turn_key,
    }
    # Dedupe per assistant message. Lock-busy retries use `{stem}:lock{n}`.
    return [PostTurnJob("memory", payload, f"memory:{turn.turn_key}")]


async def _lesson_progress_job(turn: FinishedTurn) -> list[PostTurnJob]:
    """A lesson reply updates the chat's one "Learning X" memory line (no LLM)."""
    saved = turn.saved
    if (
        saved.skip_memory_jobs
        or saved.user is None
        or not memory_switch_on(saved.user)
        or lesson_step(saved.assistant_text) is None
    ):
        return []
    return [
        PostTurnJob(
            "lesson_progress",
            {
                "user_id": str(saved.user_id),
                "chat_id": str(saved.chat_id),
                "assistant_message_id": turn.turn_key,
            },
            f"lesson_progress:{turn.turn_key}",
        )
    ]


async def _topic_job(turn: FinishedTurn) -> list[PostTurnJob]:
    saved = turn.saved
    # A voice turn may have one side only (a transcript came back empty): the title
    # reads the side there is. A photo sent with no words is its marker, not empty: read
    # as the user's words, the reply's verdict named the chat ("No Math Problem Found").
    user_message = saved.title_message or saved.user_message or saved.assistant_text
    assistant_message = saved.assistant_text or saved.user_message
    # A title is a model call: while spending is paused it waits, as the other jobs do
    # (its handler skipped it, after the job was queued and read the spend again).
    # A placeholder title ("Greeting") a later turn may replace (``title_placeholder``).
    # Small talk ("hi", "thanks") asks for no title: the first turn with a subject names
    # the chat (``title_turns.first_title_due``), and a retitle's try is not spent on it.
    placeholder = turn.title_placeholder
    if (
        turn.spend_capped
        or not (saved.run_title or placeholder)
        or not (user_message and assistant_message)
        or names_nothing(user_message)
    ):
        return []
    payload = title_job_payload(
        chat_id=saved.chat_id,
        user_id=saved.user_id,
        user_message=user_message,
        assistant_message=assistant_message,
        locale=saved.user.locale if saved.user is not None else None,
    )
    if placeholder is not None:
        return [
            PostTurnJob(
                "topic",
                {**payload, "replaces": placeholder, "turn": turn.turn_key},
                title_placeholder.retitle_job_key(saved.chat_id, turn.turn_key),
            )
        ]
    return [PostTurnJob("topic", payload, title_job_key(saved.chat_id))]


async def _compress_job(turn: FinishedTurn) -> list[PostTurnJob]:
    """One key per enqueue: a fixed ``compress:{chat}`` key was marked done for 24 h by
    turn 1's no-op run, so the chat was never compressed again that day and the middle
    of a long chat fell out of the prompt. Runs on one chat still coalesce: the
    ``chatcompress:`` lock serializes them and a run with too little pending returns
    before reading the transcript.
    """
    saved = turn.saved
    if (
        turn.spend_capped
        or not turn.settings.history_compression_enabled
        or _nothing_to_fold(turn.settings, saved)
    ):
        return []
    return [
        PostTurnJob(
            "compress",
            {"chat_id": str(saved.chat_id), "user_id": str(saved.user_id)},
            jobs.unique_dedupe_key(f"compress:{saved.chat_id}"),
        )
    ]


def _nothing_to_fold(settings: Settings, saved: SavedTurn) -> bool:
    """The chat as the turn just saved it is still under the fold trigger (``FoldRule``).

    The compress job decides from the messages after the summary's edge
    (``compaction._pending_fold``). A turn whose prompt carried all of them knows their
    size (``history_size``), plus its reply; a turn whose window holds the whole chat
    knows it too. Any other turn queues the job, which reads the chat. Most turns are
    under the trigger: each one queued a job that read three statements and its own Redis
    to do nothing.
    """
    rule = FoldRule.of(settings)
    reply_tokens = estimate_tokens(saved.assistant_text)
    if saved.history_size is not None:
        count, tokens = saved.history_size
        return not rule.over(count + 1, tokens + reply_tokens)
    if saved.window is None or saved.prior_count + 1 > len(saved.window):
        return False
    return not rule.over(len(saved.window) + 1, total_tokens(saved.window) + reply_tokens)


async def _message_index_job(turn: FinishedTurn) -> list[PostTurnJob]:
    """Memory off means no personal recall: past turns are not indexed for it either."""
    saved = turn.saved
    if (
        turn.spend_capped
        or not turn.settings.chat_history_rag_enabled
        or saved.assistant_message_id is None
        or saved.skip_memory_jobs
        or not (saved.user is None or memory_switch_on(saved.user))
    ):
        return []
    payload = {
        "user_id": str(saved.user_id),
        "chat_id": str(saved.chat_id),
        "assistant_message_id": str(saved.assistant_message_id),
    }
    if saved.user_message_id is not None:
        # The turn's own line: the chat's latest may be a newer turn's by the time it runs.
        payload["user_message_id"] = str(saved.user_message_id)
    return [
        PostTurnJob(
            "message_index",
            payload,
            f"message_index:{saved.assistant_message_id}",
        )
    ]


# The jobs a finished turn enqueues, in this order. A new post-turn job is one
# entry here (and its handler in ``background/handlers.py``).
POST_TURN_JOBS: tuple[Callable[[FinishedTurn], Awaitable[list[PostTurnJob]]], ...] = (
    _memory_job,
    _lesson_progress_job,
    _topic_job,
    _compress_job,
    _message_index_job,
)


async def enqueue_post_turn_jobs(
    redis: Redis,
    settings: Settings,
    ctx: StreamContext,
    assistant_text: str,
) -> None:
    """The jobs for a streamed turn the stream just saved."""
    await enqueue_saved_turn_jobs(redis, settings, SavedTurn.from_context(ctx, assistant_text))


async def _spend_capped(redis: Redis, settings: Settings, saved: SavedTurn) -> bool:
    """The day's cap reached, or the spend unreadable (Redis down): the jobs that spend skip."""
    reason = await quota_service.spend_pause_reason(
        quota_service.global_spend_exceeded, redis, settings
    )
    if reason is not None:
        logger.warning(
            "skipping background LLM jobs: %s user_id=%s chat_id=%s",
            reason,
            saved.user_id,
            saved.chat_id,
        )
    return reason is not None


async def enqueue_saved_turn_jobs(redis: Redis, settings: Settings, saved: SavedTurn) -> None:
    """The jobs for any committed turn, in ``POST_TURN_JOBS`` order."""
    await _enqueue_jobs(redis, settings, saved, POST_TURN_JOBS)


async def enqueue_picture_title(redis: Redis, settings: Settings, saved: SavedTurn) -> bool:
    """A regenerated picture replaces an answer. Only its naming work is missing."""
    try:
        return await _enqueue_jobs(redis, settings, saved, (_topic_job,))
    except Exception:
        logger.exception("Picture title not queued chat_id=%s", log_safe(saved.chat_id))
        return False


async def _enqueue_jobs(
    redis: Redis,
    settings: Settings,
    saved: SavedTurn,
    builders: tuple[Callable[[FinishedTurn], Awaitable[list[PostTurnJob]]], ...],
) -> bool:
    spend_capped = await _spend_capped(redis, settings, saved)
    # A full window of greetings can hide the first subject while the creation
    # cache still says untitled. A recorded placeholder supersedes run_title.
    # Only a chat past its first turn whose title may be the job's placeholder, while
    # spending runs: one read, no model call. The note decides; the title only spares
    # every other chat the read. A turn saved without its chat's title (live talk, a
    # picture, a send before the first title landed) reads the note too.
    unknown_or_placeholder = saved.chat_title is None or may_be_placeholder(saved.chat_title)
    placeholder = (
        await title_placeholder.placeholder_title(redis, saved.chat_id)
        if (saved.prior_count or not saved.run_title)
        and not spend_capped
        and unknown_or_placeholder
        else None
    )
    if saved.chat_title is not None and saved.chat_title != placeholder:
        placeholder = None
    turn = FinishedTurn(
        settings=settings,
        saved=saved,
        # The row as saved: maths' photo line ("Solve: …") is the prompt's alone, and a scanner
        # photo's reading is dropped there (``memory_extract_user_text``).
        memory_user_text=memory_extract_user_text(
            saved.title_message if saved.title_message is not None else saved.user_message
        ),
        turn_key=(
            str(saved.assistant_message_id)
            if saved.assistant_message_id is not None
            else f"prior{saved.prior_count}"
        ),
        spend_capped=spend_capped,
        title_placeholder=placeholder,
    )
    queued = [job for build in builders for job in await build(turn)]
    # One round trip for all of them; one rejected XADD loses only its own job.
    results = await jobs.enqueue_many(
        redis,
        [jobs.JobRequest(job.name, job.payload, job.dedupe_key) for job in queued],
    )
    for job, ok in zip(queued, results, strict=True):
        if not ok:
            logger.warning("Post-turn job %s not queued chat_id=%s", job.name, saved.chat_id)
    return any(results)


async def finish_turn(
    redis: Redis,
    settings: Settings,
    *,
    user: User,
    chat_id: UUID,
    user_message: str,
    assistant: Message | None,
    prior_count: int,
    run_title: bool | None = None,
    user_message_id: UUID | None = None,
) -> None:
    """After a turn chat did not stream committed (conversation's ``turn_record`` saved it):
    its title, memory, indexing and compression jobs.

    ``run_title`` defaults to a typed turn's rule (``title_turns.first_title_due``): the chat's
    first turn, or the first with a subject after greetings that named nothing ("hi", then
    "draw a cat"). Past the first turn that rule reads the chat, off the response's path: the
    jobs are queued from a tracked task (drained at shutdown). Never raises: the turn is saved.
    """
    saved = SavedTurn(
        user_id=user.id,
        chat_id=chat_id,
        user=user,
        user_message=user_message,
        assistant_text=assistant.content if assistant is not None else "",
        assistant_message_id=assistant.id if assistant is not None else None,
        prior_count=prior_count,
        run_title=run_title is not False,
        user_message_id=user_message_id,
    )
    if run_title is None and prior_count > 0:
        create_background_task(_queue_after_title_read(redis, settings, saved), name="finish_turn")
        return
    await _queue_saved_turn(redis, settings, saved)


async def _queue_after_title_read(redis: Redis, settings: Settings, saved: SavedTurn) -> None:
    ids = {saved.user_message_id, saved.assistant_message_id}
    due = await first_title_due_in_chat(
        saved.chat_id, saved.user_id, turn={row_id for row_id in ids if row_id is not None}
    )
    await _queue_saved_turn(redis, settings, replace(saved, run_title=due))


async def _queue_saved_turn(redis: Redis, settings: Settings, saved: SavedTurn) -> None:
    try:
        await enqueue_saved_turn_jobs(redis, settings, saved)
    except Exception:
        logger.exception("Post-turn jobs not queued chat_id=%s", log_safe(saved.chat_id))
