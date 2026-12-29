"""The passwords of accounts that sign in with an email.

Revision ID: 0157_user_passwords
Revises: 0156_message_user_indexes

A table of its own, not a column of ``users``: every request reads the user row, and it is
kept in the user cache. ``email_proven_at`` is null until an emailed code reached the address.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0157_user_passwords"
down_revision: Union[str, None] = "0156_message_user_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_passwords",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("email_proven_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("user_passwords")
