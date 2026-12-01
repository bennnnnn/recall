"""Shared links: a chat's public read-only copy.

Revision ID: 0143_chat_shares
Revises: 0142_memory_private_off

Share in a chat's menu now makes a link (``/s/{id}``) that anyone holding it can read
without signing in. Each row keeps the chat's title, the sharer's language and its user
and assistant messages as they were then (``modules/sharing``); later messages are not in
it. Deleting the chat or the account deletes its links (FK CASCADE). A new table only: an
expand.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0143_chat_shares"
down_revision: Union[str, None] = "0142_memory_private_off"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "chat_shares",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chat_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("locale", sa.String(length=10), nullable=False),
        sa.Column("messages", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chat_id"], ["chats.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_chat_shares_user_created", "chat_shares", ["user_id", "created_at"])
    op.create_index("ix_chat_shares_chat", "chat_shares", ["chat_id"])


def downgrade() -> None:
    op.drop_table("chat_shares")
