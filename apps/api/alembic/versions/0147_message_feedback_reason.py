"""Why a reply was disliked: ``messages.feedback_reason``.

Revision ID: 0147_message_feedback_reason
Revises: 0146_image_search_switch

A thumbs down now opens a sheet of reasons (owner, 2026-12-07); the one the user picks is
kept beside the rating as a code, never text. The column is nullable and new, so the
previous release, which never reads or writes it, still runs on this schema. The check
holds the codes only: "a reason only with a thumbs down" is the API's rule
(``chat.service.set_message_feedback`` clears it with any other rating), because the
previous release, rolled back to, changes a rating without knowing the column, and a check
tying the two would refuse its update. The check is added NOT VALID, so adding it reads no
row under the ADD COLUMN's exclusive lock, then validated in its own transaction
(``autocommit_block``), which holds only a lock that lets reads and writes go on while it
scans; a constraint left NOT VALID is one the schema check (``alembic check``) cannot read.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "0147_message_feedback_reason"
down_revision: Union[str, None] = "0146_image_search_switch"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CHECK = "ck_messages_feedback_reason"
_REASONS = "('wrong', 'no_answer', 'too_long', 'unclear', 'unsafe', 'other')"


def upgrade() -> None:
    op.add_column("messages", sa.Column("feedback_reason", sa.String(16), nullable=True))
    op.execute(
        f"ALTER TABLE messages ADD CONSTRAINT {_CHECK} "
        f"CHECK (feedback_reason IS NULL OR feedback_reason IN {_REASONS}) NOT VALID"
    )
    with op.get_context().autocommit_block():
        op.execute(f"ALTER TABLE messages VALIDATE CONSTRAINT {_CHECK}")


def downgrade() -> None:
    op.drop_constraint(_CHECK, "messages", type_="check")
    op.drop_column("messages", "feedback_reason")
