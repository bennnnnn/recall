"""Every reason a reply was disliked, and the user's note: ``messages.feedback_reasons``,
``messages.feedback_note``.

Revision ID: 0148_message_feedback_reasons
Revises: 0147_message_feedback_reason

The reasons sheet after a thumbs down now takes more than one pick (owner, 2026-12-08), so
the one ``feedback_reason`` code becomes an array of codes, NULL when there is none, and the
"Something else" choice (``other``) gives way to a note the user writes, at most 500
characters. 0147 was never released (the production database is created fresh at launch),
so the old column goes in the same step, with no release reading both. A reason saved
before this step is copied into the array, except ``other``, which names nothing now, and
one left beside a rating that is no longer a thumbs down, which is no reason (the API only
ever showed it with a down).

The checks hold every reason to the codes of ``MessageFeedbackReason``, a set array to at
least one and a note to 1 to 500 characters; "only with a thumbs down" stays the API's rule
(``messages_repository.set_feedback``). As in 0147 they are added NOT VALID, so adding them
reads no row under the ADD COLUMN's exclusive lock, then validated in their own transaction
(``autocommit_block``), whose lock lets reads and writes go on while it scans; a constraint
left NOT VALID is one the schema check (``alembic check``) cannot read.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0148_message_feedback_reasons"
down_revision: Union[str, None] = "0147_message_feedback_reason"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CHECK = "ck_messages_feedback_reasons"
_NOTE_CHECK = "ck_messages_feedback_note"
_OLD_CHECK = "ck_messages_feedback_reason"
_REASONS = "ARRAY['wrong', 'no_answer', 'too_long', 'unclear', 'unsafe']"


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("feedback_reasons", postgresql.ARRAY(sa.String(16)), nullable=True),
    )
    op.execute(
        f"ALTER TABLE messages ADD CONSTRAINT {_CHECK} CHECK (feedback_reasons IS NULL OR "
        f"(cardinality(feedback_reasons) > 0 "
        f"AND feedback_reasons <@ {_REASONS}::varchar(16)[])) NOT VALID"
    )
    op.add_column("messages", sa.Column("feedback_note", sa.Text(), nullable=True))
    op.execute(
        f"ALTER TABLE messages ADD CONSTRAINT {_NOTE_CHECK} CHECK (feedback_note IS NULL OR "
        "char_length(feedback_note) BETWEEN 1 AND 500) NOT VALID"
    )
    op.execute(
        "UPDATE messages SET feedback_reasons = ARRAY[feedback_reason]::varchar(16)[] "
        "WHERE feedback_reason IS NOT NULL AND feedback_reason <> 'other' "
        "AND feedback = 'down'"
    )
    with op.get_context().autocommit_block():
        op.execute(f"ALTER TABLE messages VALIDATE CONSTRAINT {_CHECK}")
        op.execute(f"ALTER TABLE messages VALIDATE CONSTRAINT {_NOTE_CHECK}")
    # expand-contract: no release reads feedback_reason; 0147 was never released (the
    # production database is created fresh at launch), so nothing deployed reads it.
    op.drop_constraint(_OLD_CHECK, "messages", type_="check")
    op.drop_column("messages", "feedback_reason")


def downgrade() -> None:
    op.add_column("messages", sa.Column("feedback_reason", sa.String(16), nullable=True))
    op.execute(
        f"ALTER TABLE messages ADD CONSTRAINT {_OLD_CHECK} CHECK (feedback_reason IS NULL OR "
        "feedback_reason IN ('wrong', 'no_answer', 'too_long', 'unclear', 'unsafe', 'other')) "
        "NOT VALID"
    )
    # The one column keeps the first reason picked.
    op.execute(
        "UPDATE messages SET feedback_reason = feedback_reasons[1] "
        "WHERE feedback_reasons IS NOT NULL"
    )
    with op.get_context().autocommit_block():
        op.execute(f"ALTER TABLE messages VALIDATE CONSTRAINT {_OLD_CHECK}")
    op.drop_constraint(_NOTE_CHECK, "messages", type_="check")
    op.drop_column("messages", "feedback_note")
    op.drop_constraint(_CHECK, "messages", type_="check")
    op.drop_column("messages", "feedback_reasons")
