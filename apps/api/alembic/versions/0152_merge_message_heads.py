"""Join the chat delivery and local admin migrations.

Both revisions shipped from 0150. Alembic applies whichever sibling is
missing before recording this merge. Each sibling owns its own index.
"""

revision = "0152_merge_message_heads"
down_revision = ("0151_message_identity", "0151_messages_sent_created")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
