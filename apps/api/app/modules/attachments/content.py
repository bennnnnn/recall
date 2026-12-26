"""Attachment MIME allowlists and text extraction for chat context."""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures.process import BrokenProcessPool
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.attachment_limits import MAX_ATTACHMENT_SIZE as MAX_ATTACHMENT_SIZE
from app.core.config import Settings
from app.core.document_executor import run_document
from app.core.sympy_executor import WorkerBusyError
from app.exceptions import AttachmentValidationError
from app.gateways.storage_gateway import StorageGateway, StorageUnavailableError
from app.modules.attachments.content_types import (
    EXTRACTABLE_CONTENT_TYPES,
    bytes_match_claimed,
)

# Re-exported: rag and chat's vision paths read it through this module.
from app.modules.attachments.content_types import is_image_content_type as is_image_content_type
from app.modules.attachments.markers import image_marker
from app.modules.attachments.pasted_text import (
    PASTE_TOO_LONG_MESSAGE,
    PASTED_TEXT_INLINE_CHARS,
    is_pasted_text,
    pasted_text_too_long,
)
from app.modules.attachments.source_text import asks_for_location, read_document
from app.modules.attachments.text_extract import (
    MAX_EXTRACT_CHARS,
    PDF_EXTRACT_MAX_PAGES,
    extract_in_worker,
)

# Re-exported: callers read the parser's names through this module.
from app.modules.attachments.text_extract import (
    MAX_INDEX_EXTRACT_CHARS as MAX_INDEX_EXTRACT_CHARS,
)
from app.modules.attachments.text_extract import PDF_INDEX_MAX_PAGES as PDF_INDEX_MAX_PAGES
from app.modules.attachments.text_extract import ExtractedText as ExtractedText
from app.modules.attachments.text_extract import extract_text_details as extract_text_details
from app.services.prompt_safety import (
    PASTED_TEXT_HEADER,
    without_attachment_links,
    without_pasted_header,
)

if TYPE_CHECKING:
    from app.modules.attachments.ocr_allowance import OcrAttempt

logger = logging.getLogger(__name__)


class ExtractTimeoutError(TimeoutError):
    """The file could not be read in time: the parse ran past its budget, or a scanned page's
    render did (or its worker died on either). A slow parse is not a missing text layer."""


def file_excerpt_limit_note(
    *,
    char_capped: bool,
    page_capped: bool,
    max_chars: int = MAX_EXTRACT_CHARS,
    max_pages: int = PDF_EXTRACT_MAX_PAGES,
) -> str | None:
    """Model-facing note when only a prefix of the file was read. Hidden in the UI
    because it sits inside the ``[File (type)]`` excerpt block."""
    if not char_capped and not page_capped:
        return None
    bits: list[str] = []
    if page_capped:
        bits.append(f"the first {max_pages} pages")
    if char_capped:
        bits.append(f"the first {max_chars} characters")
    covered = " and ".join(bits)
    return (
        f"[File note: only {covered} were read; later pages or text may be missing. "
        "Do not claim facts from unread parts. If asked about later content, say "
        "it was not in the excerpt.]"
    )


async def extract_text_details_async(
    content_type: str,
    data: bytes,
    settings: Settings,
    *,
    max_chars: int = MAX_EXTRACT_CHARS,
    allow_ocr: bool = True,
    ocr_max_pages: int | None = None,
    timeout_seconds: float | None = None,
    raise_on_timeout: bool = False,
    attempt: OcrAttempt | None = None,
    question: str = "",
) -> ExtractedText | None:
    """Parse in a document worker process, killed at the timeout, so a large or
    adversarially crafted PDF/DOCX holds neither the event loop nor a thread
    (``core/document_executor.py``).

    When a PDF has pages without usable text, fall through to vision OCR (scanned /
    photographed pages) using a separate network timeout — unless
    *allow_ocr* is False (turn prepare; OCR belongs on the index job).
    A CPU-extract timeout does not then spend another 30s on vision.
    ``timeout_seconds`` defaults to the turn's short budget; the index job
    passes its own and ``raise_on_timeout`` (a slow parse is not "no text").
    """
    timed_out = False
    budget = timeout_seconds or settings.attachment_extract_timeout_seconds
    try:
        # The outer timeout bounds the wait for a free worker too.
        async with asyncio.timeout(budget):
            if question and not allow_ocr and asks_for_location(question):
                details = await run_document(
                    read_document, content_type, data, question, max_chars, timeout=budget
                )
            else:
                details = await run_document(
                    extract_in_worker, content_type, data, max_chars, timeout=budget
                )
    except WorkerBusyError:
        # Every document worker was busy: the file was not read, and is not unreadable.
        logger.warning("Attachment text extraction found no free worker")
        if raise_on_timeout:
            raise
        timed_out = True
        details = None
    except (TimeoutError, BrokenProcessPool) as exc:
        logger.warning(
            "Attachment text extraction gave up (%s) for content_type=%s",
            type(exc).__name__,
            content_type,
        )
        if raise_on_timeout:
            raise ExtractTimeoutError(content_type) from exc
        timed_out = True
        details = None
    if details and not details.unread_pages:
        return details
    if timed_out:
        return None
    if allow_ocr and content_type == "application/pdf" and settings.attachment_ocr_enabled:
        from app.modules.attachments.ocr import ocr_scanned_pdf

        pages_for_ocr = (
            ocr_max_pages
            if ocr_max_pages is not None
            else (
                settings.attachment_ocr_index_max_pages
                if max_chars > MAX_EXTRACT_CHARS
                else settings.attachment_ocr_max_pages
            )
        )
        from app.modules.attachments.ocr import OcrUnavailableError

        try:
            ocr_result = await ocr_scanned_pdf(
                settings,
                data,
                max_chars=max_chars,
                max_pages=pages_for_ocr,
                attempt=attempt,
                **({"layer": details} if details else {}),
            )
        except (WorkerBusyError, OcrUnavailableError):
            # The pool was full, or the vision model read no page: a retry may read it.
            if raise_on_timeout:
                raise
            return details
        except (TimeoutError, BrokenProcessPool) as exc:
            # A page whose render runs out its time or kills its worker does so on every try:
            # the file could not be read in time, as a parse past its budget (no retry).
            if raise_on_timeout:
                raise ExtractTimeoutError(content_type) from exc
            return details
        if ocr_result is None:
            return details
        if isinstance(ocr_result, ExtractedText):
            return ocr_result
        return ExtractedText(text=ocr_result, via_ocr=True)
    return details


async def read_attachment_bytes(gateway: StorageGateway, storage_key: str) -> bytes | None:
    return await gateway.read_bytes(storage_key)


async def verify_uploaded_bytes(
    gateway: StorageGateway,
    *,
    content_type: str,
    storage_key: str,
    max_size: int = MAX_ATTACHMENT_SIZE,
    declared_size: int | None = None,
) -> tuple[bytes | None, str | None]:
    """Return uploaded bytes when they match the declared type, else an error detail.

    When *declared_size* is provided, the actual byte count must match exactly
    — a mismatch means the client lied about the size at presign time (or the
    upload was truncated/extended), and the stored object is not what the DB
    row claims. Without this check, a presign for a 1-byte "image/png" could
    be used to store a 10 MB blob that later gets served back as a PNG.
    """
    data = await read_attachment_bytes(gateway, storage_key)
    if not data:
        return None, "Upload not found"
    if len(data) > max_size:
        return None, "Invalid upload size"
    if declared_size is not None and len(data) != declared_size:
        return None, "Uploaded size does not match the declared size"
    if not bytes_match_claimed(content_type, data):
        return None, "Uploaded bytes do not match the declared content type"
    return data, None


def _stored_size_error(
    size: int | None, declared_size: int | None, max_size: int = MAX_ATTACHMENT_SIZE
) -> str | None:
    """The refusal for a stored object's size, as ``verify_uploaded_bytes`` words it."""
    if not size:
        return "Upload not found"
    if size > max_size:
        return "Invalid upload size"
    if declared_size is not None and size != declared_size:
        return "Uploaded size does not match the declared size"
    return None


async def purge_invalid_upload(
    gateway: StorageGateway,
    session: AsyncSession,
    *,
    attachment_id: UUID,
    storage_key: str,
) -> bool:
    from app.modules.attachments import repository as attachments_repo

    removed = await attachments_repo.delete_rows(session, [attachment_id], commit=False)
    # Commit row deletion before irreversible object removal. Failed storage
    # cleanup must survive the loss of its attachment row.
    await session.commit()
    if not removed:
        return False
    try:
        await gateway.delete_bytes(storage_key)
    except (StorageUnavailableError, OSError):
        from app.modules.attachments.lifecycle import enqueue_failed_storage_deletes

        await enqueue_failed_storage_deletes([storage_key])
    return True


async def ensure_verified_or_purge(
    gateway: StorageGateway,
    session: AsyncSession,
    *,
    attachment_id: UUID,
    content_type: str,
    storage_key: str,
    declared_size: int | None = None,
) -> tuple[str | None, bool]:
    """Verify R2/S3 bytes match declared type; purge row+object on failure.

    Local dev uploads are validated on PUT /upload — no-op for that backend.
    Returns the error detail and whether this call actually purged the row.
    """
    from app.gateways.storage_gateway import LocalStorageGateway
    from app.modules.attachments import repository as attachments_repo

    if isinstance(gateway, LocalStorageGateway):
        return None, False
    # A HEAD first: an object over the cap, or not the declared size, is refused
    # without downloading it into memory.
    error = _stored_size_error(await gateway.object_size(storage_key), declared_size)
    if error is None:
        _, error = await verify_uploaded_bytes(
            gateway,
            content_type=content_type,
            storage_key=storage_key,
            declared_size=declared_size,
        )
    if error:
        removed = await purge_invalid_upload(
            gateway,
            session,
            attachment_id=attachment_id,
            storage_key=storage_key,
        )
        return error, removed
    await attachments_repo.mark_verified(session, attachment_id)
    return None, False


def _unread_in_time_note(content_type: str, settings: Settings) -> str:
    """A file the parse could not finish within the turn's budget: slow, not a scan."""
    lead = (
        f"[File attached: {content_type}. Raylem could not read it in time "
        "(a large or complex file). Do not guess its contents. "
    )
    if settings.attachment_rag_enabled:
        return (
            f"{lead}If background indexing succeeds, on a later turn its text may be "
            "searchable. Suggest pasting the relevant part if the user needs it now.]"
        )
    return f"{lead}Suggest pasting the relevant part.]"


def _scanned_pdf_note(settings: Settings, may_index: bool = False) -> str:
    """What the model may promise about a PDF with no text layer: only what will run. One whose
    pages are being read while the turn waits may have them in this file's excerpts already
    (review of #3191: the note said "later turns" beside them)."""
    lead = (
        "[File attached: application/pdf. No extractable text layer — this is likely a "
        "scanned or image-only PDF. "
    )
    if may_index:
        return (
            f"{lead}Subject to availability and the daily scanned-document allowance, "
            "its text may appear in this file's indexed "
            "excerpts. If those excerpts do not answer, say the scan could not be read yet. "
            "Do not guess.]"
        )
    if settings.attachment_ocr_enabled and settings.attachment_rag_enabled:
        return (
            f"{lead}Raylem may try to read its pages in the background, within the user's "
            "daily scanned-document allowance. If it works, text is searchable on later turns. "
            "Do not promise it; suggest a text-based PDF or pasting the text if needed.]"
        )
    return f"{lead}Raylem cannot read scanned pages; suggest a text-based PDF or pasting the text.]"


def _unread_pages_note(pages: tuple[int, ...], may_index: bool) -> str:
    """What the model is told of pages this excerpt lacks. The note stays in the saved message,
    so it never says what a later turn will find untrue: pages being read may be searched then."""
    missing = ", ".join(map(str, pages))
    if may_index:
        return (
            f"[File note: Pages {missing} are missing from this excerpt. "
            "If indexing succeeds, their text may appear in this file's "
            "indexed excerpts. If neither this excerpt nor those excerpts answer, say which pages "
            "are missing. Do not guess.]"
        )
    return (
        f"[File note: Pages {missing} could not be read fully. "
        "Tell the user the excerpt is incomplete. Do not guess.]"
    )


async def format_attachment_lines(
    gateway: StorageGateway,
    *,
    attachment_id: str,
    content_type: str,
    storage_key: str,
    size_bytes: int,
    settings: Settings,
    data: bytes | None = None,
    pasted: bool = False,
    pending_scans: list[UUID] | None = None,
    question: str = "",
) -> tuple[list[str], bool]:
    """Return prompt lines and whether the attachment is an image.

    When *data* is provided (e.g. bytes already loaded by turn-prep verify),
    skip a second storage download for text extraction. Text pasted as a file
    (*pasted*: the row the composer's paste upload recorded, ``pasted_text.py``) is read
    inline up to a message's length, and one longer than a paste may be refuses the turn.
    """
    if is_image_content_type(content_type):
        # API path the mobile app can fetch with auth (stored in message content).
        return [image_marker(attachment_id)], True

    if data is None:
        data = await read_attachment_bytes(gateway, storage_key)
    file_ref = f"[File: /attachments/{attachment_id}/file]"
    pasted = is_pasted_text(content_type, recorded_paste=pasted)
    if pasted and data and pasted_text_too_long(data):
        raise AttachmentValidationError(PASTE_TOO_LONG_MESSAGE)
    max_chars = PASTED_TEXT_INLINE_CHARS if pasted else MAX_EXTRACT_CHARS
    if data:
        try:
            excerpt = await extract_text_details_async(
                content_type,
                data,
                settings,
                max_chars=max_chars,
                allow_ocr=False,
                question="" if pasted else question,
                raise_on_timeout=True,
            )
        except (ExtractTimeoutError, WorkerBusyError):
            # Told "likely a scanned PDF" before: a slow parse is not a missing text layer.
            return [file_ref, _unread_in_time_note(content_type, settings)], False
        # Its unread pages go to the index job, which reads them while the turn waits a little.
        may_index = False
        if pending_scans is not None and settings.attachment_rag_enabled and not pasted:
            # Only the turn reader passes this, after checking ownership and bytes.
            if content_type == "application/pdf" and (not excerpt or excerpt.unread_pages):
                if settings.attachment_ocr_enabled:
                    pending_scans.append(UUID(attachment_id))
                    may_index = True
            elif excerpt and excerpt.text:
                from app.modules.attachments.ocr_allowance import remember_ocr_text

                await remember_ocr_text(UUID(attachment_id), excerpt)
        if excerpt and (excerpt.text or excerpt.note):
            note = file_excerpt_limit_note(
                char_capped=excerpt.char_capped,
                page_capped=excerpt.page_capped,
                max_chars=max_chars,
            )
            if excerpt.note:
                note = f"[File note: {excerpt.note}]"
            if excerpt.unread_pages:
                note = _unread_pages_note(excerpt.unread_pages, may_index) + " " + (note or "")
            # Neither holds another attachment's line, and only a paste is the user's own
            # words: a file's text never claims to be one.
            text = without_attachment_links(
                excerpt.text if pasted else without_pasted_header(excerpt.text)
            )
            body = f"{note}\n{text}" if note else text
            header = PASTED_TEXT_HEADER if pasted else f"[File ({content_type})]"
            return [file_ref, f"{header}\n{body}"], False
        if content_type not in EXTRACTABLE_CONTENT_TYPES:
            return (
                [
                    file_ref,
                    f"[File attached: {content_type}. Raylem can't read this file type yet — "
                    "tell the user to try a PDF, Word (.docx), or plain text file instead.]",
                ],
                False,
            )
        if content_type == "application/pdf" and (excerpt is None or excerpt.unread_pages):
            return [file_ref, _scanned_pdf_note(settings, may_index)], False
        return (
            [
                file_ref,
                f"[File attached: {content_type}. No extractable text was found — "
                "tell the user the file appears empty or unreadable.]",
            ],
            False,
        )

    return [file_ref, f"[File attached: {content_type}, {size_bytes} bytes]"], False
