"""A shared link's row: a chat's visible messages as they were when it was shared."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

# ``secrets.token_urlsafe(16)``: 22 characters; the column leaves room for a longer id.
SHARE_ID_MAX_CHARS = 64


class ChatShare(Base):
    __tablename__ = "chat_shares"
    __table_args__ = (
        # Settings → Shared links, newest first; an account delete (migration 0142).
        Index("ix_chat_shares_user_created", "user_id", "created_at"),
        # A chat delete (FK CASCADE).
        Index("ix_chat_shares_chat", "chat_id"),
    )

    # The link's unguessable id (``secrets.token_urlsafe``), never the chat's.
    id: Mapped[str] = mapped_column(String(SHARE_ID_MAX_CHARS), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    chat_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chats.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str | None] = mapped_column(Text)
    # The sharer's app language when they shared: the page's own words are in it.
    locale: Mapped[str] = mapped_column(String(10), nullable=False, default="en")
    # ``[{"role": "user" | "assistant", "content": str}, …]`` oldest first
    # (``sharing.snapshot``): no system rows, attachments or server markers.
    messages: Mapped[list[dict[str, str]]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
