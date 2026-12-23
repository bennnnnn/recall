"""Record the session that registered each push token.

A logout removes this device's push token only when its own session registered it: an
owed logout that reaches the server after the same account signed in again and
registered the phone anew left that account with no reminders. Rows from before this
have none, and a logout removes them as before.
"""

import sqlalchemy as sa
from alembic import op

revision = "0154_push_token_session"
down_revision = "0153_split_push_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("push_tokens", sa.Column("session_id", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("push_tokens", "session_id")
