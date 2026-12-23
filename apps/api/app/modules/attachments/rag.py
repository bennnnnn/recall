"""Chunk + embed attachment text; retrieve into chat prompts (pgvector RAG)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Literal
from uuid import UUID

from app.core import jobs, pool_liveness, presence_cache
from app.core.config import Settings
from app.core.db import SessionLocal
from app.core.sympy_executor import WorkerBusyError
from app.gateways import embedding_gateway
from app.gateways.storage_gateway import get_storage_gateway
from app.models.orm import Attachment
from app.modules.attachments import chunks_repository as chunks_repo
from app.modules.attachments import content as attachment_content_service
from app.modules.attachments import ocr_allowance
from app.modules.attachments import repository as attachments_repo
from app.modules.attachments.content import ExtractedText, ExtractTimeoutError
from app.modules.attachments.content_types import EXTRACTABLE_CONTENT_TYPES
from app.modules.attachments.ocr import OcrUnavailableError
from app.services.chunking import chunk_text
from app.services.prompt_safety import wrap_untrusted

logger = logging.getLogger(__name__)


def _default_coverage_prefix() -> str:
    return (
        f"Indexed file text covers at most the first "
        f"{attachment_content_service.PDF_INDEX_MAX_PAGES} PDF pages and the first "
        f"{attachment_content_service.MAX_INDEX_EXTRACT_CHARS} characters. "
        "The configured chunk budget can reduce coverage further. "
        "A retrieval miss is not proof the answer is absent from unread pages. "
        "Do not invent from outside these excerpts.\n\n"
    )


_RAG_COVERAGE_PREFIX = _default_coverage_prefix()


RecordedIndexState = Literal["ready", "partial", "failed"]
_RECORDED_STATES: dict[object, RecordedIndexState] = {
    "ready": "ready",
    "partial": "partial",
    "failed": "failed",
}


def recorded_index_state(raw: object) -> RecordedIndexState | None:
    """What the file's last index run recorded: "ready", "partial" or "failed". None when no run
    has recorded one: still queued or running, or a run that ended without a word."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    return _RECORDED_STATES.get(data.get("state")) if isinstance(data, dict) else None


def _parse_index_coverage(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        max_pages = int(data["max_pages"])
        max_chars = int(data["max_chars"])
    except (KeyError, TypeError, ValueError):
        return None
    if max_pages < 1 or max_chars < 1:
        return None
    return {
        "via_ocr": bool(data.get("via_ocr")),
        "partial": data.get("state") == "partial",
        "page_aware": bool(data.get("total_pages")),
        "max_pages": max_pages,
        "max_chars": max_chars,
    }


def _coverage_prefix_for(rows: list[Attachment]) -> str:
    parsed = [_parse_index_coverage(getattr(row, "index_coverage_json", None)) for row in rows]
    usable = [item for item in parsed if item is not None]
    if not usable:
        return _RAG_COVERAGE_PREFIX
    max_pages = min(int(item["max_pages"]) for item in usable)
    max_chars = min(int(item["max_chars"]) for item in usable)
    via_ocr = any(bool(item["via_ocr"]) for item in usable)
    if any(item["partial"] for item in usable):
        return (
            "Some file content was not indexed. Only when these excerpts do not answer the "
            "question, say that part of the file could not be read. "
            "Do not infer missing content from the available excerpts.\n\n"
        )
    if via_ocr and any(item["page_aware"] for item in usable):
        return (
            "Excerpts include PDF text and page-specific optical transcriptions. "
            "Page numbers refer to the original file. A retrieval miss does not prove "
            "content is absent. Answer only from the available excerpts.\n\n"
        )
    pages_bit = f"first {max_pages} OCR'd PDF pages" if via_ocr else f"first {max_pages} PDF pages"
    return (
        f"Indexed file text covers at most the {pages_bit} and the first "
        f"{max_chars} characters. "
        "The configured chunk budget can reduce coverage further. "
        "A retrieval miss is not proof the answer is absent from unread pages. "
        "Do not invent from outside these excerpts.\n\n"
    )


def _index_coverage_payload(details: ExtractedText, settings: Settings) -> dict[str, Any]:
    max_pages = (
        settings.attachment_ocr_index_max_pages
        if details.via_ocr
        else attachment_content_service.PDF_INDEX_MAX_PAGES
    )
    return {
        "via_ocr": details.via_ocr,
        "pages_read": details.pages_read,
        "total_pages": details.total_pages,
        "unread_pages": details.unread_pages,
        "state": "partial"
        if details.unread_pages
        or details.page_capped
        or details.char_capped
        or details.format_capped
        else "ready",
        "max_pages": max_pages,
        "max_chars": attachment_content_service.MAX_INDEX_EXTRACT_CHARS,
        "page_capped": details.page_capped,
        "char_capped": details.char_capped,
    }


_RAG_MISS_NOTE = (
    "Indexed excerpts were searched but none matched this question. "
    "That is not proof the answer is absent from unread pages or the rest of "
    "the file. Do not invent from outside the file. If you cannot ground an "
    "answer in the excerpts, say so."
)

# On the reply's path, but longer than memory's live-embed budget
# (``memory_query_embed_timeout_seconds``, 0.75 s): a question about a file needs its
# excerpts, while memory falls back to its type-priority block.
_RAG_EMBED_TIMEOUT_SECONDS = 2.0


def is_indexable_attachment(row: Attachment) -> bool:
    return (
        not attachment_content_service.is_image_content_type(row.content_type)
        and row.content_type in EXTRACTABLE_CONTENT_TYPES
    )


class AttachmentUnreadableError(Exception):
    """The parse ran past its budget, or its worker died: a retry reads the same file the
    same way. Not retried (three attempts stacked parses of one hostile file)."""


class AttachmentIndexError(Exception):
    """Raised when attachment indexing fails transiently (R2 read, extraction, embedding).

    Distinguished from a legitimate "nothing to index" (image file, empty doc)
    which returns 0. A raised exception lets the worker retry (3 attempts)
    instead of the dedupe key blocking re-enqueue for 24h.
    """


async def _extract_for_index(
    settings: Settings,
    attachment_id: UUID,
    owner_id: UUID,
    storage_key: str,
    content_type: str,
) -> ExtractedText | None:
    """Read the whole file, using the owner's OCR allowance on pages that need it.

    A failed read of the bytes, no free document worker, or a scan whose every page the vision
    model failed raises :class:`AttachmentIndexError` (retried; on the last try a mixed PDF whose
    text layer was read, its scanned pages unrendered or unread, indexes that layer alone); a
    parse or a page render past its budget raises :class:`AttachmentUnreadableError` (not
    retried: it fails the same way again). Each gives back an OCR slot no page was transcribed
    with.
    """
    gateway = get_storage_gateway(settings)
    data = await attachment_content_service.read_attachment_bytes(gateway, storage_key)
    if not data:
        raise AttachmentIndexError(f"Failed to read attachment bytes for {attachment_id}")

    attempt = ocr_allowance.OcrAttempt()
    ocr_day = await ocr_allowance.reserve_ocr(settings, owner_id, content_type, attachment_id)
    try:
        details = await attachment_content_service.extract_text_details_async(
            content_type,
            data,
            settings,
            max_chars=attachment_content_service.MAX_INDEX_EXTRACT_CHARS,
            allow_ocr=ocr_day is not None,
            ocr_max_pages=settings.attachment_ocr_index_max_pages,
            timeout_seconds=settings.attachment_index_extract_timeout_seconds,
            raise_on_timeout=True,
            attempt=attempt,
        )
    except asyncio.CancelledError:
        if ocr_day is not None and not attempt.vision_started:
            try:
                await ocr_allowance.refund_ocr(owner_id, attachment_id, ocr_day)
            except Exception:
                logger.warning("OCR refund failed during cancellation", exc_info=True)
        raise
    except WorkerBusyError as exc:
        await ocr_allowance.refund_ocr(owner_id, attachment_id, ocr_day)
        raise AttachmentIndexError(f"Document worker unavailable for {attachment_id}") from exc
    except OcrUnavailableError as exc:
        # No page came back, or no worker rendered one: the slot is the owner's again, and the
        # job's retry reads it.
        await ocr_allowance.refund_ocr(owner_id, attachment_id, ocr_day)
        if exc.layer is None or not jobs.is_last_attempt():
            raise AttachmentIndexError(f"Vision OCR unavailable for {attachment_id}") from exc
        # No retry is left: a mixed PDF's typed pages are indexed, its scanned ones unread.
        ocr_day = None  # This attempt already released its share above.
        details = exc.layer
    except ExtractTimeoutError as exc:
        try:
            await ocr_allowance.refund_ocr(owner_id, attachment_id, ocr_day)
        except Exception:
            logger.warning("OCR refund failed after terminal parse timeout", exc_info=True)
        raise AttachmentUnreadableError(f"Could not read {attachment_id} in time") from exc
    await ocr_allowance.release_unused_ocr(owner_id, attachment_id, ocr_day, details)
    if details is not None:
        await ocr_allowance.remember_ocr_text(attachment_id, details)
    return details


async def _indexable_source(
    user_id: UUID, attachment_id: UUID, chat_id: UUID | None
) -> tuple[UUID, UUID, str, str] | None:
    """The row's id, owner, storage key and type, when the file is one to index; else None."""
    async with SessionLocal() as session:
        # Indexing OCRs and embeds with outside models: a consent withdrawn after the turn
        # queued the file stops it here.
        row = await attachments_repo.get_by_id(
            session, attachment_id, user_id, owner_consented=True, index_chat_id=chat_id
        )
        if row is not None and row.verified_at is not None and is_indexable_attachment(row):
            return row.id, row.user_id, row.storage_key, row.content_type
        # A consent withdrawn leaves the row: nothing will read it, and its status says so now,
        # not when the index window runs out (review of #3191). In this session: no second one.
        if row is None and await attachments_repo.get_by_id(session, attachment_id, user_id):
            await attachments_repo.set_index_coverage(
                session,
                attachment_id=attachment_id,
                user_id=user_id,
                chat_id=chat_id,
                coverage=_failed_outcome(None),
            )
    return None


async def index_attachment(
    settings: Settings,
    *,
    user_id: UUID,
    attachment_id: UUID,
    chat_id: UUID | None = None,
) -> int:
    """Extract, chunk, embed, and store chunks for one attachment. Returns chunk count.

    Short-lived sessions around the row load and ``replace_chunks`` only — the
    download / extract / embed pipeline runs with no pool checkout held, same
    discipline as ``retrieve_for_prompt``.

    Raises :class:`AttachmentIndexError` for transient failures (R2 read,
    extraction timeout, all-embeddings-failed) so the worker retries instead of
    silently succeeding and blocking re-indexing via the dedupe key.
    """
    if not settings.attachment_rag_enabled:
        return 0

    source = await _indexable_source(user_id, attachment_id, chat_id)
    if source is None:
        return 0
    row_id, owner_id, storage_key, content_type = source

    details = await ocr_allowance.recall_ocr_text(row_id)
    if details is None:
        try:
            details = await _extract_for_index(
                settings, row_id, owner_id, storage_key, content_type
            )
        except AttachmentUnreadableError:
            try:
                await _record_unreadable(owner_id, row_id, chat_id, None)
            except Exception:
                # A status write must never turn a terminal parse failure into another parse.
                logger.warning("Failed to store terminal attachment status", exc_info=True)
            raise
    if details is not None and not details.text and _read_blank(details):
        # Every page was read and none holds text: read, with nothing to search.
        await _record_coverage(
            owner_id, row_id, chat_id, _index_coverage_payload(details, settings)
        )
        return 0
    if details is None or not details.text:
        await _record_unreadable(owner_id, row_id, chat_id, details)
        return 0

    pieces = chunk_text(
        details.text,
        chunk_chars=settings.attachment_rag_chunk_chars,
        overlap=settings.attachment_rag_chunk_overlap,
    )
    truncated = len(pieces) > settings.attachment_rag_max_chunks_per_file
    pieces = pieces[: settings.attachment_rag_max_chunks_per_file]
    if not pieces:
        return 0

    try:
        vectors = await embedding_gateway.embed_many(
            settings, pieces, concurrency=settings.embedding_concurrency
        )
    except embedding_gateway.EmbeddingUnavailableError as exc:
        # A batch the provider did not embed: the job retries the whole file, not
        # stored with that batch missing as if it were done.
        raise AttachmentIndexError(f"Embedding unavailable for {attachment_id}") from exc
    embedded = list(zip(range(len(pieces)), pieces, vectors, strict=True))

    # Filter out chunks with null embeddings. If ALL failed, raise so the
    # worker retries — storing all-null chunks creates dead rows that
    # has_chunks_for_chat won't find (it requires embedding IS NOT NULL).
    successful: list[tuple[int, str, list[float] | None]] = [
        (idx, piece, vec) for idx, piece, vec in embedded if vec is not None
    ]
    failed_count = len(embedded) - len(successful)
    if failed_count > 0:
        logger.warning(
            "Attachment %s: %d/%d chunk embeddings failed",
            attachment_id,
            failed_count,
            len(embedded),
        )
    if not successful:
        raise AttachmentIndexError(
            f"All {len(embedded)} chunk embeddings failed for {attachment_id}"
        )

    coverage = _index_coverage_payload(details, settings)
    if truncated or failed_count:
        coverage["state"] = "partial"
    stored = await _store_index(owner_id, row_id, chat_id, successful, coverage)
    if stored and chat_id is not None:
        await presence_cache.mark_present(presence_cache.documents_key(chat_id))
    return len(successful) if stored else 0


def _read_blank(details: ExtractedText) -> bool:
    """A document every page of which was read (a blank scan's [empty] included), none skipped."""
    return (
        details.total_pages > 0
        and details.pages_read == details.total_pages
        and not (
            details.unread_pages
            or details.page_capped
            or details.char_capped
            or details.format_capped
        )
    )


async def record_index_failed(owner_id: UUID, row_id: UUID, chat_id: UUID | None) -> None:
    """The index job gave up on the file (its last attempt failed, or it ran out its deadline):
    "failed" is its lasting outcome, so the status never waits on a job that will not come."""
    await _record_unreadable(owner_id, row_id, chat_id, None)


async def _record_unreadable(
    owner_id: UUID, row_id: UUID, chat_id: UUID | None, details: ExtractedText | None
) -> None:
    await _record_coverage(owner_id, row_id, chat_id, _failed_outcome(details))


def _failed_outcome(details: ExtractedText | None) -> dict[str, Any]:
    """What a file no run could read records: nothing read, nothing to search."""
    total = details.total_pages if details else 0
    return {"state": "failed", "pages_read": 0, "total_pages": total}


async def _record_coverage(
    owner_id: UUID, row_id: UUID, chat_id: UUID | None, coverage: dict[str, Any]
) -> None:
    """An outcome with no chunks, for the chat the job was queued for only."""
    async with SessionLocal() as session:
        await attachments_repo.set_index_coverage(
            session, attachment_id=row_id, user_id=owner_id, chat_id=chat_id, coverage=coverage
        )


# The checks' waits: about six seconds in all, the first soon after the save.
SCAN_CHECK_WAITS = (0.5, 1, 1.5, 2.5)


async def wait_for_scans(user_id: UUID, ids: list[UUID]) -> None:
    """Give the turn's queued index jobs a short head start on retrieval, about six seconds at
    most. It ends once every file is settled: its chunks stored, or its run's outcome recorded
    with nothing to search (an unreadable scan, a blank one). An outcome an earlier run recorded
    ends it too: that file read the same way before."""
    try:
        async with asyncio.timeout(6):
            for delay in SCAN_CHECK_WAITS:
                await asyncio.sleep(delay)
                if not await _scans_unsettled(user_id, ids):
                    return
    except TimeoutError:
        return
    except Exception:
        logger.warning("Scan readiness check failed", exc_info=True)


async def _scans_unsettled(user_id: UUID, ids: list[UUID]) -> list[UUID]:
    async with SessionLocal() as session:
        found = await chunks_repo.attachments_with_chunks(session, user_id, ids)
        waiting = [attachment_id for attachment_id in ids if attachment_id not in found]
        if not waiting:
            return []
        rows = await attachments_repo.get_by_ids(session, waiting, user_id)
    # A file the user no longer has will never settle: nothing is left to wait for.
    return [row.id for row in rows if recorded_index_state(row.index_coverage_json) is None]


async def _store_index(
    owner_id: UUID,
    attachment_id: UUID,
    chat_id: UUID | None,
    chunks: list[tuple[int, str, list[float] | None]],
    coverage: dict[str, Any],
) -> bool:
    """The chunks and their coverage in one transaction: both commit, or neither does."""
    async with SessionLocal() as session:
        try:
            stored = await chunks_repo.replace_chunks(
                session,
                user_id=owner_id,
                attachment_id=attachment_id,
                chat_id=chat_id,
                chunks=chunks,
            )
            if stored:
                await attachments_repo.set_index_coverage(
                    session,
                    attachment_id=attachment_id,
                    user_id=owner_id,
                    chat_id=chat_id,
                    coverage=coverage,
                    commit=False,
                )
            await session.commit()
        except BaseException:
            await session.rollback()
            raise
    return stored


async def chat_has_document_chunks(user_id: UUID, chat_id: UUID) -> bool:
    """Whether this chat has searchable document chunks (remembered; see presence_cache)."""

    async def probe() -> bool:
        # A long chat's turn asks this before its prompt is built: one round trip, not three.
        return await pool_liveness.run_read_unit(
            SessionLocal,
            lambda session: chunks_repo.has_chunks_for_chat(session, user_id, chat_id),
        )

    return await presence_cache.cached_presence(presence_cache.documents_key(chat_id), probe)


async def retrieve_for_prompt(
    settings: Settings,
    *,
    user_id: UUID,
    chat_id: UUID,
    query: str,
) -> str:
    """Return a system-prompt block of top attachment chunks for this chat, or empty.

    Opens short-lived DB sessions around probe/search only — the embedding HTTP
    call runs with no pool checkout held, so a hung provider cannot stall TTFT
    via connection exhaustion.
    """
    if not settings.attachment_rag_enabled:
        return ""
    query = query.strip()
    if not query:
        return ""

    # Skip paid embed when this chat has no indexed chunks yet.
    try:
        if not await chat_has_document_chunks(user_id, chat_id):
            return ""
    except Exception:
        logger.warning("Attachment RAG chunk probe failed for chat_id=%s", chat_id, exc_info=True)
        return ""

    try:
        query_vec = await embedding_gateway.get_or_embed_query(
            settings,
            user_id,
            query,
            embed_timeout=_RAG_EMBED_TIMEOUT_SECONDS,
        )
    except Exception:
        logger.warning("Attachment RAG embed failed for chat_id=%s", chat_id, exc_info=True)
        return ""
    if not query_vec:
        return ""

    max_distance = None
    if settings.attachment_rag_min_similarity > 0:
        max_distance = 1.0 - settings.attachment_rag_min_similarity

    # A database or pgvector error here costs the turn its attachment context, never the
    # turn: RAG is best-effort context, like memory and to-dos. (A failed embedding is
    # the empty vector checked above.)
    filenames: dict[UUID, str] = {}
    loaded_files: list[Attachment] = []
    try:
        async with SessionLocal() as search_session:
            rows = await chunks_repo.search_semantic(
                search_session,
                user_id,
                query_vec,
                window=settings.attachment_rag_search_window,
                chat_id=chat_id,
                limit=settings.attachment_rag_chunk_limit,
                max_distance=max_distance,
            )
            att_ids = list({row.attachment_id for row in rows})
            if att_ids:
                loaded_files = await attachments_repo.get_by_ids(search_session, att_ids, user_id)
                filenames = {
                    row.id: (row.original_filename or "").strip() or "attachment"
                    for row in loaded_files
                }
    except Exception:
        logger.warning("Attachment RAG retrieval failed for chat_id=%s", chat_id, exc_info=True)
        return ""

    if not rows:
        return wrap_untrusted("attached documents", _RAG_MISS_NOTE)

    lines = []
    for i, row in enumerate(rows):
        name = filenames.get(row.attachment_id) or "attachment"
        lines.append(f"[{i + 1}] ({name}) {row.text}")
    return wrap_untrusted(
        "attached documents",
        _coverage_prefix_for(loaded_files) + "\n\n".join(lines),
    )
