"""Keep the sending device's message identity on both sides of a turn."""

import sqlalchemy as sa
from alembic import op

revision = "0151_message_identity"
down_revision = "0150_drop_live_talk_voice"
branch_labels = None
depends_on = None


_INDEX = "uq_messages_chat_client_role"


def upgrade() -> None:
    # Release the ALTER lock before scanning history. A concurrent build can leave an
    # invalid index on interruption, so a rerun repairs that case before continuing.
    with op.get_context().autocommit_block():
        op.execute("ALTER TABLE messages ADD COLUMN IF NOT EXISTS client_message_id UUID")
        if not op.get_context().as_sql:
            valid = op.get_bind().scalar(
                sa.text("SELECT indisvalid FROM pg_index WHERE indexrelid = to_regclass(:name)"),
                {"name": _INDEX},
            )
            if valid is False:
                op.drop_index(_INDEX, table_name="messages", postgresql_concurrently=True)
        op.create_index(
            _INDEX,
            "messages",
            ["chat_id", "client_message_id", "role"],
            unique=True,
            postgresql_where=sa.text("client_message_id IS NOT NULL"),
            postgresql_concurrently=True,
            if_not_exists=True,
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.drop_index(_INDEX, table_name="messages", postgresql_concurrently=True, if_exists=True)
        op.execute("ALTER TABLE messages DROP COLUMN IF EXISTS client_message_id")
