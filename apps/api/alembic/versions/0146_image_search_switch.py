"""Image search gets its own switch, apart from web search.

Revision ID: 0146_image_search_switch
Revises: 0145_drop_todo_user_created

Settings → Data controls had one switch, "Web & image search" (``web_search_enabled``), for
web searches and reference-photo lookups both. It is two switches now (owner, 2026-12-06):
``web_search_enabled`` for web search and ``image_search_enabled`` for photo lookups and the
photo above an answer (``account.settings_for_user``). Each account starts with the value its
one switch held, so nobody's lookups change. The column defaults on, so a rollback image,
which never writes it, still inserts users.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "0146_image_search_switch"
down_revision: Union[str, None] = "0145_drop_todo_user_created"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("image_search_enabled", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.execute("UPDATE users SET image_search_enabled = false WHERE web_search_enabled = false")


def downgrade() -> None:
    op.drop_column("users", "image_search_enabled")
