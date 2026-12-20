"""An index of the messages users sent, by time: the local admin's daily activity.

Revision ID: 0151_messages_sent_created
Revises: 0150_drop_live_talk_voice

The local admin (``modules/admin_console``) counts each day's messages sent and the accounts
that sent them over the last 14 days. No index of ``messages`` leads with its time (each
leads with the chat or the user), so every load of the overview read the whole table on the
production primary (review of #3148). This one holds only the users' messages, by time and
author, so the count reads the window and nothing else, from the index alone.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0151_messages_sent_created"
down_revision: Union[str, None] = "0150_drop_live_talk_voice"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEX = "ix_messages_sent_created"


def _index_valid(name: str) -> bool | None:
    """None when there is no such index; else whether Postgres may use it (0123's check)."""
    return (
        op.get_bind()
        .execute(
            sa.text("SELECT indisvalid FROM pg_index WHERE indexrelid = to_regclass(:name)"),
            {"name": name},
        )
        .scalar()
    )


def upgrade() -> None:
    # Concurrent, so sending a message never waits on the build; re-runnable, so a build that
    # failed and left the index invalid (which the planner never uses) is built again.
    with op.get_context().autocommit_block():
        if _index_valid(_INDEX) is False:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {_INDEX}")
        op.execute(
            f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {_INDEX} "
            "ON messages (created_at, user_id) WHERE role = 'user'"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {_INDEX}")
