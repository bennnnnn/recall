"""Let a thumbs down include Other alongside the existing reasons.

Revision ID: 0159_feedback_other
Revises: 0158_tone_default_casual
"""

from alembic import op

revision = "0159_feedback_other"
down_revision = "0158_tone_default_casual"
branch_labels = None
depends_on = None

_CHECK = "ck_messages_feedback_reasons"
_REASONS = "ARRAY['wrong', 'no_answer', 'too_long', 'unclear', 'unsafe', 'other']"
_PREVIOUS = "ARRAY['wrong', 'no_answer', 'too_long', 'unclear', 'unsafe']"


def _replace_check(reasons: str) -> None:
    op.execute(
        f"ALTER TABLE messages DROP CONSTRAINT {_CHECK}, "
        f"ADD CONSTRAINT {_CHECK} CHECK (feedback_reasons IS NULL OR "
        f"(cardinality(feedback_reasons) > 0 AND feedback_reasons <@ "
        f"{reasons}::varchar(16)[])) NOT VALID"
    )


def upgrade() -> None:
    _replace_check(_REASONS)
    with op.get_context().autocommit_block():
        op.execute(f"ALTER TABLE messages VALIDATE CONSTRAINT {_CHECK}")


def downgrade() -> None:
    # Keep both statements atomic. Refuse to discard any existing Other selections.
    _replace_check(_PREVIOUS)
    op.execute(f"ALTER TABLE messages VALIDATE CONSTRAINT {_CHECK}")
