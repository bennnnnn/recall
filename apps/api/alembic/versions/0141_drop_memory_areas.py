"""Drop memory_areas: the old area pages' titles and summaries.

Revision ID: 0141_drop_memory_areas
Revises: 0140_engagement_pushes

Areas, a memory page the model named per subject, are gone (owner, 2026-11-28; #2638).
Nothing writes or shows their title rows, and with this release nothing reads them
either: the data export and a memory reset no longer touch the table. Facts still filed
under an old area (``memories.topic`` ``area:<slug>``) stay and read under Other. Nothing
has been deployed (production's database is created fresh on deploy day, PRODUCTION.md
§0), so no running or rollback image reads the table. The downgrade recreates it empty,
as 0097 made it.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0141_drop_memory_areas"
down_revision: Union[str, None] = "0140_engagement_pushes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # expand-contract: this release stops reading memory_areas (the export and the memory
    # reset were its last readers); nothing has been deployed, so no running or rollback
    # image reads it.
    op.drop_table("memory_areas")


def downgrade() -> None:
    op.create_table(
        "memory_areas",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("key", sa.String(length=45), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("summary", sa.String(length=240), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "key", name="uq_memory_areas_user_key"),
    )
