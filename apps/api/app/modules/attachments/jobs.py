"""Background job: index an attachment into pgvector chunks for RAG."""

from __future__ import annotations

import asyncio
import logging
from typing import Any
from uuid import UUID

from app.core import jobs
from app.core.config import Settings
from app.core.redis import get_redis_client
from app.modules.attachments import rag as attachment_rag
from app.services import quota as quota_service

logger = logging.getLogger(__name__)

INDEX_JOB = "attachment_index"


def index_dedupe_key(attachment_id: str, chat_id: UUID) -> str:
    """One index run per file per chat; a Library file sent to another chat runs again."""
    return f"{INDEX_JOB}:{attachment_id}:{chat_id}"


async def enqueue_index_jobs(
    settings: Settings, *, user_id: UUID, chat_id: UUID, attachment_ids: list[str]
) -> set[str]:
    """Index a turn's documents once its user message (and their links) committed.

    Not after the reply: a turn that ends without reply text (an error, a stop,
    an intercept) still gets its files indexed. Indexing embeds and may OCR, so
    the global spend cap skips it like the other background LLM jobs. Never
    raises: the user's message is already saved. Returns the files queued, one
    round trip for all of them: a turn waits only on a file a job will read. A file
    whose XADD got no answer counts as queued: Redis may have added it.
    """
    if not attachment_ids or not settings.attachment_rag_enabled:
        return set()
    queued = await _queue(settings, user_id, chat_id, attachment_ids)
    # A file no job will read records it at once: its status said "processing" until the
    # index window ran out, about two and a half hours (review of #3191).
    await asyncio.gather(
        *(
            _record_gave_up(user_id, attachment_id, chat_id)
            for attachment_id in attachment_ids
            if attachment_id not in queued
        ),
        # Each logs its own failure and never raises: no write is cancelled by another's.
        return_exceptions=True,
    )
    return queued


async def _queue(
    settings: Settings, user_id: UUID, chat_id: UUID, attachment_ids: list[str]
) -> set[str]:
    try:
        redis = get_redis_client()
        if await quota_service.global_spend_exceeded(redis, settings):
            logger.warning("skipping attachment index: global spend cap user_id=%s", user_id)
            return set()
        # Each file is queued whatever happens to the others (one rejected XADD loses only it).
        queued = await jobs.enqueue_many(
            redis,
            [
                jobs.JobRequest(
                    INDEX_JOB,
                    {
                        "attachment_id": attachment_id,
                        "user_id": str(user_id),
                        "chat_id": str(chat_id),
                    },
                    dedupe_key=index_dedupe_key(attachment_id, chat_id),
                )
                for attachment_id in attachment_ids
            ],
        )
    except Exception:
        logger.exception("Attachment index enqueue failed chat_id=%s", chat_id)
        return set()
    # A file not queued was logged and reported by ``enqueue_many``. One with no answer may be
    # queued: recorded failed, a job that then read it was shown unreadable for good (#3191).
    return {
        attachment_id
        for attachment_id, ok in zip(attachment_ids, queued, strict=True)
        if ok is not False
    }


# The job's own deadline ends this much before the worker's, so the file records its outcome.
_OUTCOME_MARGIN_S = 15.0


def _own_deadline(settings: Settings) -> float | None:
    timeout = float(settings.job_timeout_seconds)
    return max(timeout - _OUTCOME_MARGIN_S, timeout / 2) if timeout > 0 else None


async def _record_gave_up(user_id: UUID, attachment_id: UUID | str, chat_id: UUID | None) -> None:
    try:
        await attachment_rag.record_index_failed(user_id, UUID(str(attachment_id)), chat_id)
    except Exception:
        # The status's age bound still settles it.
        logger.warning("Index outcome not recorded attachment_id=%s", attachment_id, exc_info=True)


def _ids(payload: dict[str, Any]) -> tuple[UUID, UUID, UUID | None] | None:
    try:
        chat_raw = payload.get("chat_id")
        return (
            UUID(str(payload["attachment_id"])),
            UUID(str(payload["user_id"])),
            UUID(str(chat_raw)) if chat_raw else None,
        )
    except (KeyError, TypeError, ValueError):
        logger.warning("attachment_index job missing ids payload=%s", payload)
        return None


async def record_not_run(payload: dict[str, Any]) -> None:
    """A queued run skipped (a spend cap after it was queued): the file records it, else its
    status read "processing" until the index window ran out (review of #3191). Never raises."""
    ids = _ids(payload)
    if ids is not None:
        attachment_id, user_id, chat_id = ids
        await _record_gave_up(user_id, attachment_id, chat_id)


async def index_attachment_job(settings: Settings, payload: dict[str, Any]) -> None:
    """Best-effort — never raises into the chat path (jobs runner catches)."""
    if not settings.attachment_rag_enabled:
        return
    ids = _ids(payload)
    if ids is None:
        return
    attachment_id, user_id, chat_id = ids

    try:
        async with asyncio.timeout(_own_deadline(settings)) as own:
            count = await attachment_rag.index_attachment(
                settings,
                user_id=user_id,
                attachment_id=attachment_id,
                chat_id=chat_id,
            )
    except attachment_rag.AttachmentUnreadableError as exc:
        # Dead-lettered, not retried: the same file would time out the same way.
        raise jobs.JobDiscardError(str(exc)) from exc
    except Exception as exc:
        # The worker dead-letters a run past its deadline at once, and a last attempt's failure:
        # the file records it, else its status waits on a job that is not coming.
        ran_out = isinstance(exc, TimeoutError) and own.expired()
        if ran_out or jobs.is_last_attempt():
            await _record_gave_up(user_id, attachment_id, chat_id)
        if ran_out:
            # Dead-lettered as the worker's own deadline does, so the hourly pass replays it.
            raise jobs.JobGaveUpError(f"Indexing {attachment_id} ran out its deadline") from exc
        raise
    if count:
        logger.info(
            "Indexed attachment_id=%s chunks=%s chat_id=%s",
            attachment_id,
            count,
            chat_id,
        )
