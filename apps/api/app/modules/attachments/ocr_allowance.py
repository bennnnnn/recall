"""A scanned PDF's vision OCR takes one of its owner's daily scanned-document slots.

Pages without a usable text layer are read with vision (up to
``ATTACHMENT_OCR_INDEX_MAX_PAGES`` calls), so it costs like a stack of photos.
The index job takes one ``document_ocr`` slot (``DAILY_SCANNED_DOCUMENT_LIMIT*``,
Pro 100 a day) before it may OCR. Each file the job reads counts, a resend's copy
of a Library file included: the copy is read again, and the copy never passes the
presign's document count. At the cap the file stays attached and its text layer,
if any, is still read; a scanned one is just not searchable that day. A PDF that
needs no vision calls gets its slot back, one whose OCR found nothing
keeps it spent, since its vision calls already ran.

On a plan whose scanned documents follow its messages (``follow_messages``, Free)
there is no slot: the PDF came with a sent message, which covers its OCR, so the
reserve takes nothing and a refund has nothing to give back.

One file takes one slot however often its index job runs: the slot is recorded
per attachment with the charge, so a retry after an embedding or storage failure
reuses it instead of charging again, and a run that fails before OCR could run
gives it back. Text OCR produced is kept briefly, so that retry does not pay
for the same vision calls twice.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import zlib
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from redis.asyncio.client import Pipeline
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError, WatchError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core import jobs
from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.core.redis import get_redis_client
from app.modules.attachments.text_extract import ExtractedText
from app.repositories import users as users_repo
from app.services.quota import counters

logger = logging.getLogger(__name__)

_OCR_CONTENT_TYPE = "application/pdf"
# Outlives the daily counter, so a late retry never charges a second slot.
_SLOT_TTL_SECONDS = counters.DAILY_TTL


def _ocr_text_ttl() -> int:
    # Include jitter, every attempt at its deadline and time waiting in the queue.
    return math.ceil(jobs.attempts_span_s(get_settings().job_timeout_seconds)) + 3600


def _slot_key(attachment_id: UUID) -> str:
    return f"recall:attachment_ocr_slot:{attachment_id}"


def _text_key(attachment_id: UUID) -> str:
    return f"recall:attachment_ocr_text:v3:{attachment_id}"


def _as_day(raw: object) -> date | None:
    text = raw.decode() if isinstance(raw, bytes) else raw
    try:
        return date.fromisoformat(text) if isinstance(text, str) else None
    except ValueError:
        return None


def may_need_ocr(content_type: str, settings: Settings) -> bool:
    """A file of this type may be read with vision OCR by its index job."""
    return content_type == _OCR_CONTENT_TYPE and settings.attachment_ocr_enabled


async def _start_slot(pipe: Pipeline, key: str, owner: UUID, cap: int | None) -> date | None:
    """Queue a first reservation under the caller's WATCH on the still-absent slot."""
    day = counters.utc_today()
    counter = counters.daily_key(counters.COUNTERS["document_ocr"].prefix, owner, day)
    await pipe.watch(counter)
    if cap is not None and int(await pipe.get(counter) or 0) >= cap:
        return None
    pipe.multi()
    pipe.incr(counter)
    pipe.expire(counter, counters.DAILY_TTL, nx=True)
    pipe.set(key, day.isoformat(), ex=_SLOT_TTL_SECONDS)
    return day


async def _change_slot(
    attachment_id: UUID,
    user_id: UUID,
    *,
    create: bool = False,
    cap: int | None = None,
    release: date | None = None,
) -> date | None:
    """Start, join or leave a slot. Return its day when reserving.

    One job owns the day key. Other chats indexing the same Library file add a share
    before they can start OCR. A job that spent its share leaves it until expiry.
    The first charge and last refund each commit with the slot change and its
    receipt. A lost EXEC reply cannot turn a first reservation into a join.
    """
    key = _slot_key(attachment_id)
    # One receipt per operation, shared by its transaction retries. Redis can
    # report a lost EXEC reply as a WatchError, even after applying the change.
    receipt = f"{key}:change:{uuid4()}"
    try:
        return await _apply_slot(
            key,
            receipt,
            (user_id, cap) if create else None,
            (user_id, release) if release is not None else None,
        )
    except asyncio.CancelledError:
        try:
            if release is not None:
                # Finish the same refund. Its original EXEC may still commit,
                # so watch and check the *same* receipt before releasing a share.
                await _apply_slot(key, receipt, None, (user_id, release))
            else:
                # Claiming the watched receipt invalidates a late reservation.
                # If the reservation won, give back exactly our share.
                redis = get_redis_client()
                if not await redis.set(receipt, "cancelled", nx=True, ex=3600):
                    await refund_ocr(user_id, attachment_id, _as_day(await redis.get(receipt)))
        except Exception:
            logger.warning("OCR slot cleanup failed during cancellation", exc_info=True)
        raise


async def _apply_slot(
    key: str,
    receipt: str,
    create: tuple[UUID, int | None] | None,
    release: tuple[UUID, date] | None,
) -> date | None:
    redis = get_redis_client()
    for attempt in range(8):
        try:
            async with redis.pipeline(transaction=True) as pipe:
                await pipe.watch(key, receipt)
                if attempt or release is not None:
                    committed = _as_day(await pipe.get(receipt))
                    if committed is not None:
                        return committed if release is None else None
                held = _as_day(await pipe.get(key))
                if held is None:
                    if create is None:
                        return None
                    held = await _start_slot(pipe, key, *create)
                    if held is None:
                        return None
                elif release is not None and held != release[1]:
                    return None
                else:
                    shares = f"{key}:extra:{held}"
                    await pipe.watch(shares)
                    extra = int(await pipe.get(shares) or 0)
                    counter = None
                    if release is not None and not extra:
                        counter = counters.daily_key(
                            counters.COUNTERS["document_ocr"].prefix, release[0], held
                        )
                        await pipe.watch(counter)
                        usage = int(await pipe.get(counter) or 0)
                    pipe.multi()
                    if release is None:
                        pipe.incr(shares)
                        pipe.expire(shares, _SLOT_TTL_SECONDS)
                    elif extra:
                        pipe.decr(shares)
                    else:
                        if counter is not None and usage > 0:
                            pipe.set(counter, usage - 1, keepttl=True)
                        pipe.delete(key, shares)
                pipe.set(receipt, held.isoformat(), ex=3600)
                try:
                    await pipe.execute()
                except (RedisConnectionError, RedisTimeoutError, ConnectionError, TimeoutError):
                    # Only a lost transaction reply warrants a transport retry.
                    continue
                return held if release is None else None
        except WatchError:
            continue
    # The final EXEC can lose its reply too.
    committed = _as_day(await redis.get(receipt))
    if committed is not None:
        return committed if release is None else None
    raise RedisError("OCR reservation changed repeatedly")


@dataclass
class OcrAttempt:
    """Cancellation gives back this attempt's share only before vision begins."""

    vision_started: bool = False


async def reserve_ocr(
    settings: Settings,
    user_id: UUID,
    content_type: str,
    attachment_id: UUID,
) -> date | None:
    """The UTC day this file's slot came from, or None: OCR is off, not a PDF, or at the cap."""
    if not may_need_ocr(content_type, settings):
        return None
    held = await _change_slot(attachment_id, user_id)
    if held is not None:
        return held
    async with SessionLocal() as session:
        user = await users_repo.get_by_id(session, user_id)
    if user is None:
        return None
    if counters.follows_messages("document_ocr", user, settings):
        # The sent message covers it: no slot, no record, so a refund gives back nothing.
        return counters.utc_today()
    cap = (
        None
        if counters.unlimited("document_ocr", user, settings)
        else counters.limit("document_ocr", user, settings)
    )
    day = await _change_slot(attachment_id, user_id, create=True, cap=cap)
    if day is None:
        logger.info("Scanned-PDF OCR skipped at the day's scanned-document cap user_id=%s", user_id)
    return day


async def refund_ocr(user_id: UUID, attachment_id: UUID, day: date | None) -> None:
    """Give this file's slot back: no vision call ran for it."""
    if day is None:
        return
    await _change_slot(attachment_id, user_id, release=day)


async def release_unused_ocr(
    user_id: UUID, attachment_id: UUID, day: date | None, details: ExtractedText | None
) -> None:
    """Give the slot back when no vision call read the PDF: it was read from its text layer,
    or nothing of it could be rendered or read (``None``)."""
    if details is None or not details.via_ocr:
        await refund_ocr(user_id, attachment_id, day)


async def remember_ocr_text(attachment_id: UUID, details: ExtractedText) -> None:
    """Share complete inline parses with indexing and OCR results with job retries. A blank
    scan's OCR is a result too (every page read, none with text): kept, a retry of its coverage
    write never renders and transcribes the pages again."""
    if details.via_ocr or details.render_failed:
        if not details.text and not details.pages_read:
            return
    elif (
        not details.text
        or details.char_capped
        or details.page_capped
        or details.unread_pages
        or details.format_capped
    ):
        return
    fields = {
        "text": details.text,
        "via_ocr": details.via_ocr,
        "render_failed": details.render_failed,
        "total_pages": details.total_pages,
        "pages_read": details.pages_read,
        "unread_pages": details.unread_pages,
        "char_capped": details.char_capped,
        "page_capped": details.page_capped,
    }
    packed = base64.b64encode(zlib.compress(json.dumps(fields).encode())).decode("ascii")
    ttl = _ocr_text_ttl() if details.via_ocr or details.render_failed else 300
    key = _text_key(attachment_id)
    try:
        redis = get_redis_client()
        for _ in range(4):
            try:
                async with redis.pipeline(transaction=True) as pipe:
                    await pipe.watch(key)
                    previous = _unpack_text(await pipe.get(key))
                    if previous is not None and _coverage(previous) >= _coverage(details):
                        return
                    if previous is not None:
                        ttl = max(ttl, int(await pipe.ttl(key)))
                    pipe.multi()
                    pipe.set(key, packed, ex=ttl)
                    await pipe.execute()
                    return
            except WatchError:
                continue
    except Exception:
        logger.warning("Could not keep OCR text attachment_id=%s", attachment_id, exc_info=True)


def _coverage(details: ExtractedText) -> tuple[bool, int, int, int]:
    """Relinking an immutable file can overlap two jobs. Prefer whole, then more pages."""
    complete = not (
        details.char_capped
        or details.page_capped
        or details.render_failed
        or details.unread_pages
        or details.pages_read < details.total_pages
    )
    return complete, details.pages_read, -len(details.unread_pages), len(details.text)


def _unpack_text(packed: object) -> ExtractedText | None:
    try:
        if not isinstance(packed, str) or not packed:
            return None
        fields = json.loads(zlib.decompress(base64.b64decode(packed)))
        return ExtractedText(
            text=str(fields["text"]),
            char_capped=bool(fields.get("char_capped")),
            page_capped=bool(fields.get("page_capped")),
            via_ocr=bool(fields["via_ocr"]),
            render_failed=bool(fields.get("render_failed")),
            total_pages=int(fields["total_pages"]),
            pages_read=int(fields["pages_read"]),
            unread_pages=tuple(fields["unread_pages"]),
        )
    except (TypeError, KeyError, ValueError, zlib.error):
        logger.warning("Could not decode cached attachment text", exc_info=True)
        return None


async def recall_ocr_text(attachment_id: UUID) -> ExtractedText | None:
    """Only after checking the immutable attachment row and its owner."""
    try:
        return _unpack_text(await get_redis_client().get(_text_key(attachment_id)))
    except Exception:
        logger.warning("Kept OCR text unreadable attachment_id=%s", attachment_id, exc_info=True)
        return None
