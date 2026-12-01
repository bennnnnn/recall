"""Users: the paid period RevenueCat says the plan is in.

Revision ID: 0143_plan_period
Revises: 0142_memory_private_off

Live talk minutes count per billing month, from the day the paid period started, and a
free trial gets its own short allowance (owner, 2026-11-30; pre-launch review H12). The
server read only the plan from RevenueCat's subscriber record; it now keeps when the
entitlement's current period started (``purchase_date``) and whether it is a trial
(``period_type``). Expand only: two nullable or defaulted columns.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0143_plan_period"
down_revision: Union[str, None] = "0142_memory_private_off"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("plan_period_started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users",
        sa.Column("plan_trial", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("users", "plan_trial")
    op.drop_column("users", "plan_period_started_at")
