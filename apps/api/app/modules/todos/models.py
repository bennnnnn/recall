import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TodoItem(Base):
    __tablename__ = "todo_items"
    __table_args__ = (
        Index("ix_todo_user_created", "user_id", "created_at"),
        Index("ix_todo_user_topic_sort", "user_id", "topic", "sort_order"),
        # DB index (migration 0021) is actually a partial index:
        #   CREATE INDEX ix_todo_user_open_due ON todo_items (user_id, due_at)
        #   WHERE checked = false AND due_at IS NOT NULL
        Index(
            "ix_todo_user_open_due",
            "user_id",
            "due_at",
            postgresql_where=text("checked = false AND due_at IS NOT NULL"),
        ),
        # A chat delete (FK SET NULL), migration 0116.
        Index("ix_todo_items_chat", "chat_id", postgresql_where=text("chat_id IS NOT NULL")),
        # The per-minute push and email reminder scans, which name no user (migration 0117).
        Index(
            "ix_todo_push_due",
            "due_at",
            "id",
            postgresql_where=text(
                "checked = false AND notification_sent_at IS NULL AND due_at IS NOT NULL"
            ),
        ),
        Index(
            "ix_todo_email_due",
            "due_at",
            "id",
            postgresql_where=text(
                "checked = false AND email_sent_at IS NULL AND recurrence_rule IS NULL "
                "AND due_at IS NOT NULL"
            ),
        ),
        # Partial unique on (user_id, lower(content), due_at, due_has_time) for
        # open dated rows lives in migrations 0084 and 0127 (`uq_todo_open_content_due`)
        # so SQLite `__table__.create()` fixtures are not bound to a Postgres expression.
        Index("ix_todo_user_id", "user_id", "id"),
        # The phone's id for one create: a retry of it finds the row (migration 0138).
        Index(
            "uq_todo_user_client_id",
            "user_id",
            "client_id",
            unique=True,
            postgresql_where=text("client_id IS NOT NULL"),
        ),
        CheckConstraint("source IN ('user')", name="ck_todo_items_source"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chats.id", ondelete="SET NULL"), nullable=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    topic: Mapped[str] = mapped_column(String(200), nullable=False, default="General")
    checked: Mapped[bool] = mapped_column(Boolean, default=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # False: a date alone, held at the start of its day, with no reminder (due_day.py,
    # migration 0127). An undated to-do keeps true.
    due_has_time: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    recurrence_rule: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sort_order: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The id the phone made for the create that added this row; a create sent again under it
    # (its answer was lost) returns this row and adds nothing. None for a chat card's add.
    client_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # The checklist inside it, in order: ``[{"id": str, "content": str, "checked": bool}]``,
    # read and written whole (``subtasks.py``, migration 0139). JSON on SQLite, where the
    # repository's real-SQL tests build this table.
    subtasks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB().with_variant(JSON(), "sqlite"),
        nullable=False,
        default=list,
        server_default=text("'[]'"),
    )
    notification_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="user", default="user"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    # When due_at was last set, and nothing else: the reminder instant reads it
    # (due_reminders.reminder_instant), so a title edit, a reorder or an uncheck never
    # moves a reminder (migration 0122).
    due_set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
