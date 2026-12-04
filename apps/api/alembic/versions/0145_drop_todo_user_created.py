"""Drop the to-do index no query reads.

Revision ID: 0145_drop_todo_user_created
Revises: 0144_chat_shares

``ix_todo_user_created`` (``user_id, created_at``, from 0008) serves no query: the To-do
list orders by topic first (``ix_todo_user_topic_sort``), and nothing else filters or sorts
a user's to-dos by when they were made. The development database's statistics show no scan
of it, while every insert and delete still kept it up to date. Dropping an index breaks no
query of the previous release, so a rollback image still runs. Dropped CONCURRENTLY so
writes keep flowing; the downgrade builds it again the same way.
"""

from collections.abc import Sequence
from typing import Union

from alembic import op

revision: str = "0145_drop_todo_user_created"
down_revision: Union[str, None] = "0144_chat_shares"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEX = "ix_todo_user_created"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index(_INDEX, table_name="todo_items", postgresql_concurrently=True, if_exists=True)


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index(
            _INDEX,
            "todo_items",
            ["user_id", "created_at"],
            postgresql_concurrently=True,
            if_not_exists=True,
        )
