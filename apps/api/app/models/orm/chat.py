from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.core.ids import uuid7

if TYPE_CHECKING:
    from app.models.orm.user import User

# A message as a reader sees it, which the drawer's search matched and quoted: a user
# message up to its first attachment line (the server's ``[File: /attachments/…]`` /
# ``[Image: /attachments/…]`` markers and the file's extracted text follow the words
# they typed; a typed "[File a bug]" is theirs), a reply without its ``[Image: …]`` lines.
# Kept by Postgres (migration 0124), so every writer is covered. Nothing reads it since the
# drawer's search was removed (2026-12-05); a later migration drops it with its index.
MESSAGE_SEARCH_TEXT_SQL = r"""CASE WHEN role = 'user'
THEN regexp_replace(content, '(^|\n)\[(File|Image): /attachments/[\s\S]*$', '')
ELSE regexp_replace(content, '(^|\n)\[Image: /attachments/[^\n]*', '', 'g') END"""


class Chat(Base):
    __tablename__ = "chats"
    __table_args__ = (
        Index("ix_chats_user_updated", "user_id", "updated_at"),
        Index("ix_chats_user_archived", "user_id", "archived"),
        # The drawer's pages, newest first by (updated_at, id), each in its own
        # predicate (migration 0123): dated chats, then archived ones.
        Index(
            "ix_chats_user_recent",
            "user_id",
            "updated_at",
            "id",
            postgresql_where=text("pinned IS false AND archived IS false"),
        ),
        Index(
            "ix_chats_user_archived_recent",
            "user_id",
            "updated_at",
            "id",
            postgresql_where=text("archived IS true"),
        ),
        # The hourly delete of abandoned drafts by age (data retention).
        Index("ix_chats_created", "created_at"),
        # Unread since the drawer's search was removed (2026-12-05); a later migration drops it.
        # DB index (migration 0021) is actually:
        #   CREATE INDEX ix_chats_title_trgm ON chats USING gin (title gin_trgm_ops)
        #   WHERE title IS NOT NULL AND title <> ''
        # Plain Index() can't express the gin/trgm opclass or the partial predicate;
        # declared on `title` so autogenerate knows an index with this name exists
        # here and won't propose dropping it.
        Index("ix_chats_title_trgm", "title"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str | None] = mapped_column(String)
    model: Mapped[str] = mapped_column(String, default="free-chat")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Rolling summary of messages older than the recent window (history compression)
    summary: Mapped[str | None] = mapped_column(Text)
    summary_message_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Last activity: a reply or a picture turn (chats_repository.touch_by_id). Pinning,
    # renaming, archiving, a generated title or a compacted history is not activity,
    # so none of them moves the chat to Today in the drawer.
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(back_populates="chats")
    # passive_deletes defers child removal to the DB's ON DELETE CASCADE
    # (messages.chat_id is NOT NULL, so the ORM must NOT try to null it out)
    messages: Mapped[list[Message]] = relationship(back_populates="chat", passive_deletes=True)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        # Composite (chat_id, created_at, id) serves the tuple-cursor
        # pagination queries in modules/conversation/messages_repository.py, which order by
        # (created_at DESC, id DESC) and filter on (created_at, id) — the
        # id tiebreaker makes the sort stable when two messages share a
        # millisecond timestamp. See migration 0063.
        Index("ix_messages_chat_created_id", "chat_id", "created_at", "id"),
        Index(
            "uq_messages_chat_client_role",
            "chat_id",
            "client_message_id",
            "role",
            unique=True,
            postgresql_where=text("client_message_id IS NOT NULL"),
        ),
        Index("ix_messages_chat_role", "chat_id", "role"),
        Index("ix_messages_user_id", "user_id"),
        # The messages users sent, by time: the local admin's daily activity (migration 0151).
        Index(
            "ix_messages_sent_created",
            "created_at",
            "user_id",
            postgresql_where=text("role = 'user'"),
        ),
        # DB index (migration 0124) is actually:
        #   CREATE INDEX ix_messages_user_search_text_trgm ON messages
        #   USING gin (user_id, search_text gin_trgm_ops)
        # (btree_gin), so a search read one user's trigrams; unread since the drawer's search
        # was removed (2026-12-05), a later migration drops it. Plain Index() can't express
        # the opclass; declared so autogenerate knows an index with this name exists here
        # and won't propose dropping it.
        Index("ix_messages_user_search_text_trgm", "user_id", "search_text"),
        CheckConstraint("role IN ('user', 'assistant', 'system')", name="ck_messages_role"),
        CheckConstraint(
            "feedback IS NULL OR feedback IN ('up', 'down')", name="ck_messages_feedback"
        ),
        # At least one reason, each a code of ``MessageFeedbackReason`` (migration 0148).
        # Only with a thumbs down is the API's rule (``messages_repository.set_feedback``).
        # Postgres only (array operators and casts): the tests that build this table in
        # SQLite could not create it.
        CheckConstraint(
            "feedback_reasons IS NULL OR (cardinality(feedback_reasons) > 0 "
            "AND feedback_reasons <@ "
            "ARRAY['wrong', 'no_answer', 'too_long', 'unclear', 'unsafe']"
            "::varchar(16)[])",
            name="ck_messages_feedback_reasons",
        ).ddl_if(dialect="postgresql"),
        # The thumbs-down note: trimmed and blank-free by the API, at most 500 characters.
        # Postgres only: SQLite has no char_length, and its insert would fail on the check.
        CheckConstraint(
            "feedback_note IS NULL OR char_length(feedback_note) BETWEEN 1 AND 500",
            name="ck_messages_feedback_note",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "completion IS NULL OR completion IN ('interrupted', 'user_stop')",
            name="ck_messages_completion",
        ),
    )

    # uuid7 so (created_at, id) cursors stay time-stable when created_at ties.
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    chat_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chats.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    client_message_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    role: Mapped[str] = mapped_column(String, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Read-only: Postgres derives it from content (MESSAGE_SEARCH_TEXT_SQL).
    search_text: Mapped[str | None] = mapped_column(
        Text, Computed(MESSAGE_SEARCH_TEXT_SQL, persisted=True)
    )
    model: Mapped[str | None] = mapped_column(String)
    feedback: Mapped[str | None] = mapped_column(String)  # 'up' | 'down' | None
    # Why a thumbs down: the ``MessageFeedbackReason`` codes picked, in the order given;
    # None when none were, and with any other rating.
    # (JSON in the tests that build this table in SQLite, which has no arrays.)
    feedback_reasons: Mapped[list[str] | None] = mapped_column(
        ARRAY(String(16)).with_variant(JSON(), "sqlite")
    )
    # What the user wrote under the reasons, in their own words: never in analytics or logs.
    feedback_note: Mapped[str | None] = mapped_column(Text)
    # A reply that did not finish: 'user_stop' (Stop) or 'interrupted'; None when it did.
    completion: Mapped[str | None] = mapped_column(String(16))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    chat: Mapped[Chat] = relationship(back_populates="messages")
