"""A user's messages by time; the removed drawer search's two indexes go.

Revision ID: 0156_message_user_indexes
Revises: 0155_users_memory_on_since

``ix_messages_user_search_text_trgm`` served the drawer's search, removed 2026-12-05. Nothing
read it since, and every saved message still filed each three letters of its text in it: about
1 ms an insert of 500 words, 0.05 ms without. ``ix_messages_user_created`` serves the
reads of one user's newest messages, which read and sorted every message of theirs, and takes
over from ``ix_messages_user_id``, whose column it starts with.

``ix_chats_title_trgm``, the same search's on titles, goes with it.

``messages.search_text`` stays for the release still serving, which selects it; this one
names it nowhere, so the next migration to touch ``messages`` can drop it.
"""

from collections.abc import Sequence
from typing import Union

from alembic import op

revision: str = "0156_message_user_indexes"
down_revision: Union[str, None] = "0155_users_memory_on_since"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        # A build cut short leaves an invalid index IF NOT EXISTS would keep.
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_messages_user_created")
        op.execute(
            "CREATE INDEX CONCURRENTLY ix_messages_user_created "
            "ON messages (user_id, created_at, id)"
        )
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_messages_user_id")
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_messages_user_search_text_trgm")
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_chats_title_trgm")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_chats_title_trgm "
            "ON chats USING gin (title gin_trgm_ops) WHERE title IS NOT NULL AND title <> ''"
        )
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_messages_user_search_text_trgm "
            "ON messages USING gin (user_id, search_text gin_trgm_ops)"
        )
        op.execute(
            "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_messages_user_id ON messages (user_id)"
        )
        op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_messages_user_created")
