"""When the user last turned memory on: nothing said before it is learned.

Revision ID: 0155_users_memory_on_since
Revises: 0154_users_email_lower

Memory's passes and the past-chat index read only lines said after it
(``history_rag.learned_after``). Null for an account that never turned memory off.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0155_users_memory_on_since"
down_revision: Union[str, None] = "0154_users_email_lower"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("memory_on_since", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "memory_on_since")
