"""Attachment gallery, upload verification, and download policy."""

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import jobs, presence_cache
from app.core.config import Settings, get_settings
from app.core.log_text import log_safe
from app.core.redis import get_redis_client
from app.exceptions import DomainError
from app.gateways.storage_gateway import (
    LocalStorageGateway,
    StorageGateway,
    StorageUnavailableError,
    get_storage_gateway,
)
from app.models.orm import Attachment, User
from app.models.schemas.page import Page
from app.modules.attachments import chunks_repository as chunks_repo
from app.modules.attachments import repository as attachments_repo
from app.modules.attachments.content import MAX_ATTACHMENT_SIZE, purge_invalid_upload
from app.modules.attachments.content_types import bytes_match_claimed, is_image_content_type
from app.modules.attachments.lifecycle import delete_storage_keys, enqueue_failed_storage_deletes
from app.modules.attachments.markers import strip_attachment_from_content
from app.modules.attachments.quota import has_current_upload_reservation, refund_upload
from app.modules.attachments.rag import recorded_index_state
from app.modules.attachments.schemas import (
    AttachmentListItemOut,
    AttachmentOut,
    AttachmentStatusesOut,
    AttachmentStatusOut,
)
from app.modules.attachments.thumbnails import thumbnail_bytes, thumbnail_edge
from app.modules.attachments.upload import AttachmentUploadError, cancel_pending_upload
from app.modules.attachments.verify import verify_upload_once
from app.modules.conversation import history as chat_history

logger = logging.getLogger(__name__)


class AttachmentWorkflowError(DomainError):
    """An attachment read, upload or delete refusal."""


@dataclass(frozen=True)
class FileAccess:
    content_type: str
    local_path: Path | None = None
    redirect_url: str | None = None
    body: bytes | None = None


async def _refund_upload(
    user: User,
    row: Attachment,
) -> None:
    if has_current_upload_reservation(row):
        await refund_upload(get_redis_client(), row)


async def _verified_row(
    session: AsyncSession,
    settings: Settings,
    user: User,
    attachment_id: UUID,
):
    row = await attachments_repo.get_by_id(session, attachment_id, user.id)
    # End the read before any storage I/O: a thumbnail (R2 reads, a resize queued two at
    # a time, an R2 write) held this pooled connection idle in transaction throughout.
    await session.commit()
    if row is None:
        raise AttachmentWorkflowError("Not found", status_code=404)
    gateway = get_storage_gateway(settings)
    if row.verified_at is None:
        if isinstance(gateway, LocalStorageGateway):
            raise AttachmentWorkflowError(
                "The attachment has not finished uploading", status_code=409
            )
        await _verify_or_refuse(session, settings, gateway, user, row)
    return row, gateway


async def _verify_or_refuse(
    session: AsyncSession,
    settings: Settings,
    gateway: StorageGateway,
    user: User,
    row: Attachment,
) -> None:
    """Check an R2 upload once; refuse it (refunding a purged upload's slot) when bad."""
    result = await verify_upload_once(session, settings, gateway, row, user.id)
    if result.busy:
        raise AttachmentWorkflowError(
            "The upload is still being checked. Try again shortly.",
            status_code=409,
            code="upload_verifying",
            headers={"Retry-After": "2"},
        )
    if result.error:
        if result.removed:
            await _refund_upload(user, row)
        raise AttachmentWorkflowError(result.error, status_code=400)


async def list_attachments(
    session: AsyncSession,
    settings: Settings,
    user: User,
    *,
    category: str | None,
    q: str | None,
    limit: int,
    cursor: str | None,
) -> Page[AttachmentListItemOut]:
    # The cursor follows the last row read, a row dropped below for a lost file included.
    rows, next_cursor = await attachments_repo.list_for_gallery(
        session,
        user.id,
        category=category,
        q=q,
        limit=limit,
        cursor=cursor,
    )
    message_ids = [row.message_id for row in rows if row.message_id is not None]
    chat_meta = await attachments_repo.chat_meta_for_message_ids(session, message_ids)
    gateway = get_storage_gateway(settings)
    items: list[AttachmentListItemOut] = []
    for row in rows:
        if (
            isinstance(gateway, LocalStorageGateway)
            and gateway.resolve_local_path(row.storage_key) is None
        ):
            # Neon still has the row after /tmp (or a moved datadir) lost the blob.
            await _drop_row_for_missing_file(session, row.id)
            continue
        url = f"/attachments/{row.id}/file"
        chat_id, chat_title = (
            chat_meta.get(row.message_id, (None, None)) if row.message_id else (None, None)
        )
        items.append(
            AttachmentListItemOut(
                id=row.id,
                content_type=row.content_type,
                size_bytes=row.size_bytes,
                download_url=url,
                source=row.source,
                created_at=row.created_at,
                chat_id=chat_id,
                message_id=row.message_id,
                original_filename=row.original_filename,
                chat_title=chat_title,
                pasted=row.pasted,
            )
        )
    return Page(items=items, next_cursor=next_cursor)


async def delete_attachment(
    session: AsyncSession,
    settings: Settings,
    user: User,
    attachment_id: UUID,
) -> None:
    """Cancel a pending upload or remove a Library item (bytes, row, chat marker)."""
    row = await attachments_repo.get_by_id(session, attachment_id, user.id)
    if row is None:
        raise AttachmentWorkflowError("Not found", status_code=404)
    if row.message_id is None:
        try:
            await cancel_pending_upload(session, settings, user=user, attachment_id=attachment_id)
        except AttachmentUploadError as exc:
            raise AttachmentWorkflowError(
                exc.message, status_code=exc.status_code, code=exc.code
            ) from exc
        return
    await _delete_library_attachment(session, settings, user, row)


async def _delete_library_attachment(
    session: AsyncSession,
    settings: Settings,
    user: User,
    row: Attachment,
) -> None:
    message_id = row.message_id
    storage_key = row.storage_key
    # A document's chunks go with its row: the chat may have no indexed file left.
    indexed_in: UUID | None = None
    if message_id is not None:
        # Under the row lock: its text is rewritten from this read.
        message = await chat_history.message_for_user(session, message_id, user.id, for_update=True)
        if message is not None:
            if not is_image_content_type(row.content_type):
                indexed_in = message.chat_id
            next_content = strip_attachment_from_content(message.content, row.id)
            if next_content:
                message.content = next_content
            else:
                await session.delete(message)
    await attachments_repo.delete_rows(session, [row.id], commit=False)
    await session.commit()
    if indexed_in is not None:
        # Else the chat's remembered "has documents" kept every turn embedding its
        # question and telling the model no excerpt of the deleted file matched.
        await presence_cache.forget_presence(presence_cache.documents_key(indexed_in))
    failed = await delete_storage_keys(settings, [storage_key] if storage_key else [])
    await enqueue_failed_storage_deletes(failed)


class _UploadTooLarge(Exception):
    pass


async def _read_upload_capped(stream: AsyncIterator[bytes], max_bytes: int) -> bytes:
    """Read the body without buffering past the declared/max size."""
    parts: list[bytes] = []
    size = 0
    async for chunk in stream:
        if not chunk:
            continue
        size += len(chunk)
        if size > max_bytes:
            raise _UploadTooLarge
        parts.append(chunk)
    return b"".join(parts)


async def store_local_upload(
    session: AsyncSession,
    settings: Settings,
    user: User,
    attachment_id: UUID,
    stream: AsyncIterator[bytes],
) -> None:
    gateway = get_storage_gateway(settings)
    if not isinstance(gateway, LocalStorageGateway):
        raise AttachmentWorkflowError("Use presigned upload", status_code=501)
    pending = await attachments_repo.get_by_id(session, attachment_id, user.id)
    # Read the body with no transaction open: the row lock and its pooled
    # connection were held for the whole 10 MB stream.
    await session.commit()
    if pending is None:
        raise AttachmentWorkflowError("Not found", status_code=404)
    if pending.message_id is not None:
        raise AttachmentWorkflowError("Attachment is already linked to a message", status_code=409)
    data, detail = await _read_local_upload(stream, pending)

    row = await attachments_repo.get_by_id(session, attachment_id, user.id, for_update=True)
    if row is None:
        raise AttachmentWorkflowError("Not found", status_code=404)
    if row.message_id is not None:
        raise AttachmentWorkflowError("Attachment is already linked to a message", status_code=409)
    if row.verified_at is not None:
        if detail is None and await gateway.read_bytes(row.storage_key) == data:
            return
        raise AttachmentWorkflowError("The attachment has already been uploaded", status_code=409)
    if detail:
        removed = await purge_invalid_upload(
            gateway,
            session,
            attachment_id=row.id,
            storage_key=row.storage_key,
        )
        if removed:
            await _refund_upload(user, row)
        raise AttachmentWorkflowError(detail, status_code=400)

    await gateway.write_bytes(row.storage_key, data)
    await attachments_repo.mark_verified(session, row.id)


async def _read_local_upload(
    stream: AsyncIterator[bytes], row: Attachment
) -> tuple[bytes, str | None]:
    """The body, capped at the declared size, and the refusal for it (None when valid)."""
    cap = min(MAX_ATTACHMENT_SIZE, max(row.size_bytes, 0))
    try:
        data = await _read_upload_capped(stream, cap)
    except _UploadTooLarge:
        return b"", "Invalid upload size"
    if not data or len(data) > MAX_ATTACHMENT_SIZE:
        return data, "Invalid upload size"
    if len(data) != row.size_bytes:
        return data, "Uploaded size does not match the declared size"
    if not bytes_match_claimed(row.content_type, data):
        return data, "Uploaded bytes do not match the declared content type"
    return data, None


async def confirm_upload(
    session: AsyncSession,
    settings: Settings,
    user: User,
    attachment_id: UUID,
) -> None:
    row = await attachments_repo.get_by_id(session, attachment_id, user.id)
    await session.commit()  # the check below downloads the whole object: no transaction open
    if row is None:
        raise AttachmentWorkflowError("Not found", status_code=404)
    if row.verified_at is not None:
        return  # checked before: a repeat confirm never downloads the object again
    gateway = get_storage_gateway(settings)
    if isinstance(gateway, LocalStorageGateway):
        raise AttachmentWorkflowError("The attachment has not finished uploading", status_code=409)
    await _verify_or_refuse(session, settings, gateway, user, row)


async def _drop_row_for_missing_file(session: AsyncSession, attachment_id: UUID) -> None:
    """Remove a gallery row whose bytes are already gone (best-effort)."""
    try:
        await attachments_repo.delete_rows(session, [attachment_id], commit=True)
    except Exception:
        logger.exception("Failed to drop missing-file attachment row %s", attachment_id)


async def get_file_access(
    session: AsyncSession,
    settings: Settings,
    user: User,
    attachment_id: UUID,
    *,
    width: int | None = None,
) -> FileAccess:
    row, gateway = await _verified_row(session, settings, user, attachment_id)
    edge = thumbnail_edge(width)
    if edge is not None and is_image_content_type(row.content_type):
        try:
            thumb = await thumbnail_bytes(gateway, settings, row.storage_key, edge)
        except StorageUnavailableError:
            raise
        except Exception:
            logger.exception("Thumbnail resize failed attachment_id=%s", log_safe(attachment_id))
            raise AttachmentWorkflowError("Could not resize image", status_code=422) from None
        if thumb is None:
            await _drop_row_for_missing_file(session, row.id)
            raise AttachmentWorkflowError("File missing", status_code=404)
        body, content_type = thumb
        return FileAccess(content_type=content_type, body=body)
    if isinstance(gateway, LocalStorageGateway):
        path = gateway.resolve_local_path(row.storage_key)
        if path is None:
            logger.warning(
                "attachment blob missing on disk attachment_id=%s storage_key=%s",
                log_safe(attachment_id),
                row.storage_key,
            )
            await _drop_row_for_missing_file(session, row.id)
            raise AttachmentWorkflowError("File missing", status_code=404)
        return FileAccess(content_type=row.content_type, local_path=path)
    return FileAccess(
        content_type=row.content_type,
        redirect_url=await gateway.presign_download(row.storage_key),
    )


def _index_window() -> timedelta:
    """How long after its latest link a file's index job can still be at work: every retry's
    wait and every attempt run to its deadline. A job that gives up records "failed" itself;
    past this, a file with no outcome was lost (a spend-capped turn queued none, or it
    predates outcomes)."""
    return timedelta(seconds=jobs.attempts_span_s(get_settings().job_timeout_seconds))


def _file_status(row: Attachment, indexed: bool, now: datetime) -> AttachmentStatusOut:
    try:
        coverage = json.loads(row.index_coverage_json or "{}")
        if not isinstance(coverage, dict):
            coverage = {}
    except (TypeError, ValueError):
        coverage = {}
    partial = (
        coverage.get("state") == "partial"
        or coverage.get("char_capped")
        or coverage.get("page_capped")
    )
    state: Literal["processing", "ready", "partial", "failed"] = "processing"
    stored = recorded_index_state(row.index_coverage_json)
    if indexed:
        state = "partial" if partial else "ready"
    elif stored == "failed" or stored == "ready":
        # A document read whole with no text in it (a blank scan) has no chunks, yet is read.
        state = stored
    elif stored is None and now - (row.linked_at or row.created_at) > _index_window():
        # Nothing will read it now: "processing" would read "Reading file…" for good.
        state = "failed"
    return AttachmentStatusOut(
        id=row.id,
        indexed=indexed,
        created_at=row.created_at,
        original_filename=row.original_filename,
        state=state,
        pages_read=coverage.get("pages_read", 0),
        total_pages=coverage.get("total_pages", 0),
    )


async def index_statuses(
    session: AsyncSession, user: User, attachment_ids: list[UUID]
) -> AttachmentStatusesOut:
    """Whether each file is indexed for chat, in two queries and with no presign: a chat's
    page shows a line for each document still being read, and asked one file at a time
    (``get_download``) it cost a request, a presign and a query per file (network audit
    2026-12-05). A file the user no longer has is left out. An image is always ready; a
    document whose upload is not yet verified is not yet indexed."""
    ids = list(dict.fromkeys(attachment_ids))
    rows = await attachments_repo.get_by_ids(session, ids, user.id)
    documents = [
        row.id
        for row in rows
        if row.verified_at is not None and not is_image_content_type(row.content_type)
    ]
    with_chunks = await chunks_repo.attachments_with_chunks(session, user.id, documents)
    await session.commit()
    by_id = {row.id: row for row in rows}
    now = datetime.now(UTC)
    return AttachmentStatusesOut(
        statuses=[
            _file_status(row, is_image_content_type(row.content_type) or row.id in with_chunks, now)
            for row in (by_id[attachment_id] for attachment_id in ids if attachment_id in by_id)
        ]
    )


async def get_download(
    session: AsyncSession,
    settings: Settings,
    user: User,
    attachment_id: UUID,
) -> AttachmentOut:
    row, gateway = await _verified_row(session, settings, user, attachment_id)
    url = (
        f"/attachments/{attachment_id}/file"
        if isinstance(gateway, LocalStorageGateway)
        else await gateway.presign_download(row.storage_key)
    )
    indexed = True
    if not is_image_content_type(row.content_type):
        try:
            indexed = await chunks_repo.has_chunks_for_attachment(session, user.id, attachment_id)
        except Exception:
            logger.warning(
                "attachment indexed probe failed id=%s", log_safe(attachment_id), exc_info=True
            )
            indexed = False
    return AttachmentOut(
        id=row.id,
        content_type=row.content_type,
        size_bytes=row.size_bytes,
        download_url=url,
        created_at=row.created_at,
        indexed=indexed,
        original_filename=row.original_filename,
    )
