"""Separate completed answers from suggestions, preserving existing opt-outs."""

import sqlalchemy as sa
from alembic import op

revision = "0153_split_push_preferences"
down_revision = "0152_merge_message_heads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("push_answers_enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.execute("UPDATE users SET push_answers_enabled = false WHERE NOT push_engagement_enabled")


def downgrade() -> None:
    # With only one switch, respect either opt-out.
    op.execute("UPDATE users SET push_engagement_enabled = false WHERE NOT push_answers_enabled")
    op.drop_column("users", "push_answers_enabled")
