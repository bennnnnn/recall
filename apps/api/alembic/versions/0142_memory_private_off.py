"""Sensitive memory off for every account; a fact keeps the user's words it came from.

Revision ID: 0142_memory_private_off
Revises: 0141_drop_memory_areas

The owner's decision (2026-11-30, pre-launch review B2) reverses 0130's: health, money,
legal and similar facts are kept and used only when the user asks Recall to remember one
or turns on Include sensitive topics. Every existing account is turned off too (nothing
has been deployed; the development accounts are disposable), so no account keeps a
default it never chose.

``memories.source_quote`` holds the user's words a fact was read from (``grounding``):
deleting the fact drops the past-chat snippets that say them (H5), not only those near
the fact's vector. Nullable: facts written by hand, and those saved before, have none.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0142_memory_private_off"
down_revision: Union[str, None] = "0141_drop_memory_areas"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The quote's room on the model's op (``schemas.MEMORY_QUOTE_MAX_LENGTH``).
_QUOTE_MAX = 600


def upgrade() -> None:
    op.execute("ALTER TABLE users ALTER COLUMN memory_include_sensitive SET DEFAULT false")
    op.execute("UPDATE users SET memory_include_sensitive = false")
    op.add_column("memories", sa.Column("source_quote", sa.String(_QUOTE_MAX), nullable=True))


def downgrade() -> None:
    op.drop_column("memories", "source_quote")
    # The accounts' earlier choices are not known: they stay off.
    op.execute("ALTER TABLE users ALTER COLUMN memory_include_sensitive SET DEFAULT true")
