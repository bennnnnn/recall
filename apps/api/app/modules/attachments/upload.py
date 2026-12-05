"""Presign + pending-row orchestration for attachment uploads."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.redis import get_redis_client
from app.exceptions import DomainError
from app.gateways.storage_gateway import UnconfiguredStorageGateway, get_storage_gateway
from app.models.orm import User
from app.modules.attachments import repository as attachments_repo
from app.modules.attachments.content import MAX_ATTACHMENT_SIZE
from app.modules.attachments.content_types import (
    is_allowed_content_type,
    normalize_content_type,
)
from app.modules.attachments.models import ORIGINAL_FILENAME_MAX_CHARS
from app.modules.attachments.pasted_text import (
    PASTE_TOO_LONG_MESSAGE,
    PASTED_TEXT_MAX_BYTES,
    is_pasted_text,
)
from app.modules.attachments.quota import (
    has_current_upload_reservation,
    record_upload_slot,
    refund_upload,
    upload_counter,
)
from app.modules.attachments.schemas import AttachmentPresignOut, UploadPurpose
from app.modules.attachments.storage_quota import (
    has_room_for,
    library_presign,
    storage_full_message,
)
from app.services.quota import counters
from app.services.quota.chat_messages import has_message_left
from app.services.quota.messages import quota_exceeded_message

# Uploads switched off or with no storage behind them: no outage waiting clears.
ATTACHMENTS_OFF_CODE = "attachments_off"


class AttachmentUploadError(DomainError):
    """An upload refusal; the phone names the type, size and daily limit by code."""


def sanitize_original_filename(name: str | None) -> str | None:
    """Basename only, cut to the column's width. Reject empty / traversal names."""
    if name is None:
        return None
    base = name.strip().replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not base or base in (".", ".."):
        return None
    return base[:ORIGINAL_FILENAME_MAX_CHARS]


def _check_paste(purpose: UploadPurpose, content_type: str, size_bytes: int) -> bool:
    """Whether the upload is the composer's paste, refused when it cannot be one.

    Only the purpose makes a paste (``pasted_text.py``): plain text, at most one paste long.
    """
    if purpose != "paste":
        return False
    if not is_pasted_text(content_type, recorded_paste=True):
        # A paste is plain text; anything else sent as one is refused, never read as words.
        raise AttachmentUploadError(
            "Unsupported content type", status_code=400, code="unsupported_type"
        )
    if size_bytes > PASTED_TEXT_MAX_BYTES:
        raise AttachmentUploadError(PASTE_TOO_LONG_MESSAGE, status_code=400, code="paste_too_long")
    return True


async def create_presigned_upload(
    session: AsyncSession,
    settings: Settings,
    *,
    user: User,
    content_type: str,
    size_bytes: int,
    filename: str | None = None,
    purpose: UploadPurpose = "chat",
) -> AttachmentPresignOut:
    """Validate, check Library room, reserve the day's slot (or, on a plan whose uploads
    follow messages, check one is left), presign, create a pending row.

    Both backends presign (local returns an API upload URL), so the Library total
    is checked here for both.
    """
    if not is_allowed_content_type(content_type):
        raise AttachmentUploadError(
            "Unsupported content type", status_code=400, code="unsupported_type"
        )
    if size_bytes <= 0 or size_bytes > MAX_ATTACHMENT_SIZE:
        raise AttachmentUploadError("Invalid file size", status_code=400, code="invalid_size")
    original_filename = sanitize_original_filename(filename)
    pasted = _check_paste(purpose, content_type, size_bytes)

    normalized = normalize_content_type(content_type)
    redis = get_redis_client()
    # One presign at a time per account: the Library total read and the pending row that
    # adds to it are one step, so uploads racing the read cannot pass it together.
    async with library_presign(redis, user.id):
        room = await has_room_for(session, settings, user, size_bytes)
        await session.commit()  # end the read: no transaction open across the presign
        if not room:
            raise AttachmentUploadError(
                storage_full_message(user), status_code=409, code="storage_full"
            )

        gateway = get_storage_gateway(settings)
        if isinstance(gateway, UnconfiguredStorageGateway):
            raise AttachmentUploadError(
                "Attachment storage is not configured",
                status_code=503,
                code=ATTACHMENTS_OFF_CODE,
            )

        counter = upload_counter(normalized)
        # A plan whose uploads follow its messages takes no upload slot: a chat file goes
        # out with a message, so it may come while one is left, and the send takes it. A
        # profile photo or a picture's reference photo is sent with no message.
        if (
            purpose in ("chat", "paste")
            and counters.follows_messages(counter, user, settings)
            and not await has_message_left(redis, user, settings)
        ):
            raise AttachmentUploadError(
                quota_exceeded_message(user), status_code=429, code="quota_exceeded"
            )
        # On a plan whose uploads follow its messages the reserve takes no slot: nothing to
        # give back or record.
        took_slot = not counters.follows_messages(counter, user, settings)
        reserved_day = await counters.reserve(counter, redis, user, settings)
        if not reserved_day:
            raise AttachmentUploadError(
                counters.limit_message(counter, user), status_code=429, code="daily_limit"
            )

        try:
            presigned = await gateway.presign_upload(
                user_id=str(user.id),
                content_type=normalized,
                size_bytes=size_bytes,
            )
            attachment_id = UUID(presigned.attachment_id)
            await attachments_repo.create_pending(
                session,
                attachment_id=attachment_id,
                user_id=user.id,
                storage_key=presigned.storage_key,
                content_type=normalized,
                size_bytes=size_bytes,
                original_filename=original_filename,
                pasted=pasted,
                commit=False,
            )
            await session.commit()
        except Exception:
            if took_slot:
                await counters.refund(counter, redis, user.id, day=reserved_day)
            raise
        if took_slot:
            await record_upload_slot(redis, attachment_id, reserved_day)

    return AttachmentPresignOut(
        attachment_id=attachment_id,
        upload_url=presigned.upload_url,
        headers=presigned.headers,
        api_upload=presigned.api_upload,
    )


async def cancel_pending_upload(
    session: AsyncSession,
    settings: Settings,
    *,
    user: User,
    attachment_id: UUID,
) -> None:
    """Delete a pending upload's bytes/row and refund the image quota slot if any."""
    row = await attachments_repo.get_by_id(session, attachment_id, user.id)
    if row is None:
        raise AttachmentUploadError("Not found", status_code=404)
    if row.message_id is not None:
        raise AttachmentUploadError(
            "Attachment is already linked to a message",
            status_code=409,
        )

    # The conditional DELETE also fences a concurrent send that links this row.
    removed = await attachments_repo.delete_unlinked_returning(session, [attachment_id])
    if not removed:
        raise AttachmentUploadError("Attachment is no longer pending", status_code=409)
    from app.modules.attachments.lifecycle import (
        delete_storage_keys,
        enqueue_failed_storage_deletes,
    )

    failed = await delete_storage_keys(settings, removed)
    await enqueue_failed_storage_deletes(failed)
    if has_current_upload_reservation(row):
        await refund_upload(get_redis_client(), row)
