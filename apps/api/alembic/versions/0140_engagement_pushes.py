"""Engagement pushes in, to-do reminder emails out.

Revision ID: 0140_engagement_pushes
Revises: 0139_todo_subtasks

Push notifications replace the reminder email (the owner's call, 2026-11-28: Expo push
is free, the email was not). The account's switch for the email
(``users.email_reminders_enabled``) and a to-do's email marker
(``todo_items.email_sent_at``, with its scan index ``ix_todo_email_due``) go: no code
reads or writes them any more. Nothing has been deployed (production's database is
created fresh on deploy day, PRODUCTION.md §0), so no running or rollback image reads
them either.

Added: ``users.push_engagement_enabled`` (on by default, under the master push switch),
and what the engagement pushes sent, which the nudge cycle reads: when the last one of
any kind went out, how many in a row no turn followed, the last two nudges' times and
the chat and kind of the last nudge (a follow-up question may follow a pick-up there). The nudge cycle's scan reads only users with push and
engagement pushes on (``ix_users_engagement_scan``). The downgrade restores the dropped
columns empty, as their old defaults left them for a new row.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "0140_engagement_pushes"
down_revision: Union[str, None] = "0139_todo_subtasks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SCAN_PREDICATE = "push_notifications_enabled IS true AND push_engagement_enabled IS true"
_EMAIL_DUE_PREDICATE = (
    "checked = false AND email_sent_at IS NULL AND recurrence_rule IS NULL AND due_at IS NOT NULL"
)


def upgrade() -> None:
    # expand-contract: this release stops reading users.email_reminders_enabled and
    # todo_items.email_sent_at (the reminder email is gone); nothing has been deployed,
    # so no running or rollback image reads either.
    op.drop_index("ix_todo_email_due", table_name="todo_items", if_exists=True)
    op.drop_column("todo_items", "email_sent_at")
    op.drop_column("users", "email_reminders_enabled")
    op.add_column(
        "users",
        sa.Column(
            "push_engagement_enabled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )
    op.add_column(
        "users", sa.Column("engagement_pushed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users",
        sa.Column("engagement_unanswered", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("users", sa.Column("nudge_pushed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "users", sa.Column("nudge_prev_pushed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("users", sa.Column("nudge_chat_id", UUID(as_uuid=True), nullable=True))
    op.add_column("users", sa.Column("nudge_kind", sa.String(16), nullable=True))
    op.create_index(
        "ix_users_engagement_scan", "users", ["id"], postgresql_where=sa.text(_SCAN_PREDICATE)
    )


def downgrade() -> None:
    op.drop_index("ix_users_engagement_scan", table_name="users")
    for column in (
        "nudge_kind",
        "nudge_chat_id",
        "nudge_prev_pushed_at",
        "nudge_pushed_at",
        "engagement_unanswered",
        "engagement_pushed_at",
        "push_engagement_enabled",
    ):
        op.drop_column("users", column)
    # Back on an old image the email cycle runs again: every existing account starts with
    # the email off (a new one gets the old default, on), and every open dated to-do counts
    # as emailed, so none push already reminded about is emailed all at once.
    op.add_column(
        "users",
        sa.Column(
            "email_reminders_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.alter_column("users", "email_reminders_enabled", server_default=sa.true())
    op.add_column(
        "todo_items", sa.Column("email_sent_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        "UPDATE todo_items SET email_sent_at = now() WHERE checked = false AND due_at IS NOT NULL"
    )
    op.create_index(
        "ix_todo_email_due",
        "todo_items",
        ["due_at", "id"],
        postgresql_where=sa.text(_EMAIL_DUE_PREDICATE),
    )
