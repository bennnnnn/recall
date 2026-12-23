"""An index of the users' emails in lower case: email-code sign-in finds the account.

Revision ID: 0154_users_email_lower
Revises: 0153_split_push_preferences

Sign-in by an emailed code (``modules/account/email_code.py``) finds the account by the
address the person types, whatever case Google or Apple stored it in
(``users_repo.get_by_address``). Without this index each start read the whole table.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0154_users_email_lower"
down_revision: Union[str, None] = "0153_split_push_preferences"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEX = "ix_users_email_lower"


def _index_valid(name: str) -> bool | None:
    """None when there is no such index; else whether Postgres may use it (0123's check)."""
    return (
        op.get_bind()
        .execute(
            sa.text("SELECT indisvalid FROM pg_index WHERE indexrelid = to_regclass(:name)"),
            {"name": name},
        )
        .scalar()
    )


def upgrade() -> None:
    # Concurrent, so a sign-in never waits on the build; re-runnable over a failed build.
    with op.get_context().autocommit_block():
        if _index_valid(_INDEX) is False:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {_INDEX}")
        op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {_INDEX} ON users (lower(email))")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {_INDEX}")
