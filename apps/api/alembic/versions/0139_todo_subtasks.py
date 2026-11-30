"""A to-do's sub-tasks: a checklist inside it.

Revision ID: 0139_todo_subtasks
Revises: 0138_todo_client_id

Each to-do holds an ordered list of sub-tasks, ``[{"id", "content", "checked"}]``, in one
JSONB column: the list is read and written whole with its to-do (an edit sends the whole
checklist), never queried on its own, so it needs no table of its own. Every existing row
starts with none. A column with a constant server default: an expand, and on Postgres 11+
no table rewrite.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0139_todo_subtasks"
down_revision: Union[str, None] = "0138_todo_client_id"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "todo_items",
        sa.Column(
            "subtasks",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("todo_items", "subtasks")
