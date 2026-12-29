"""A new account's replies start casual, not professional.

The owner, 2026-12-29, reversing their 2026-11-11 default (0130): banter was held to
Professional's "no slang". Only the column default changes: an existing account keeps its tone.

Revision ID: 0158_tone_default_casual
Revises: 0157_user_passwords
"""

from collections.abc import Sequence
from typing import Union

from alembic import op

revision: str = "0158_tone_default_casual"
down_revision: Union[str, None] = "0157_user_passwords"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ALTER COLUMN response_tone SET DEFAULT 'casual'")


def downgrade() -> None:
    op.execute("ALTER TABLE users ALTER COLUMN response_tone SET DEFAULT 'professional'")
