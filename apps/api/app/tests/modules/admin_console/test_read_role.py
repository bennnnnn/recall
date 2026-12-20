"""Every page's read runs as ``raylem_admin_read`` would: with only the grants
docs/PRODUCTION.md writes for it.

The other tests here run as the database's owner, who can read every column, so a query that
reads one more column (``users.name``, say) passed them all and failed in production with
"permission denied" (review of #3148). This one makes a role from the doc's own GRANT lines,
switches to it for the transaction and runs each read through it; Postgres itself refuses an
ungranted column. The role and its grants go with the test's rollback.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.admin_console import links, queries
from app.modules.sharing import service as sharing_service

from .seed import TODAY, seed

_PRODUCTION = Path(__file__).resolve().parents[6] / "docs" / "PRODUCTION.md"
_ROLE = "raylem_admin_read"
# The doc's grants to the role on its tables and schema (its database's CONNECT is the
# connection's, which a test already has).
_GRANT = re.compile(rf"GRANT (?:SELECT|USAGE)\b[^;]*?\bTO {_ROLE};", re.S)


def _grants(role: str) -> list[str]:
    statements = _GRANT.findall(_PRODUCTION.read_text(encoding="utf-8"))
    assert len(statements) >= 4, "the doc's grants were not found: the test no longer sees them"
    return [statement.replace(f"TO {_ROLE};", f"TO {role}") for statement in statements]


async def _as_read_role(session: AsyncSession) -> None:
    role = f"admin_read_check_{uuid4().hex[:12]}"
    await session.execute(text(f"CREATE ROLE {role} NOLOGIN"))
    for statement in _grants(role):
        await session.execute(text(statement))
    # Creating a role gives its creator ADMIN on it, not the right to become it.
    await session.execute(text(f"GRANT {role} TO current_user"))
    await session.execute(text(f"SET LOCAL ROLE {role}"))


async def test_every_page_reads_only_what_the_read_role_is_granted(
    db_session: AsyncSession,
) -> None:
    seeded = await seed(db_session)
    await _as_read_role(db_session)

    assert await queries.days(db_session, TODAY)
    assert await queries.top_spenders(db_session, TODAY - timedelta(days=13), TODAY)
    assert await queries.plan_counts(db_session)
    assert await queries.pro_accounts(db_session)
    assert await queries.find_account(db_session, str(seeded.pro_id)) is not None
    assert await queries.find_account(db_session, seeded.pro_email.upper()) is not None
    await queries.account_usage(db_session, seeded.pro_id, TODAY)
    assert await sharing_service.list_shares(db_session, seeded.pro_id)
    assert await links.find_link(db_session, seeded.share_id) is not None


async def test_a_column_outside_the_grants_is_refused(db_session: AsyncSession) -> None:
    """The check itself: the role is held to the grants, so this test can fail."""
    seeded = await seed(db_session)
    await _as_read_role(db_session)
    with pytest.raises(DBAPIError, match="permission denied"):
        await db_session.execute(
            text("SELECT name FROM users WHERE id = :id"), {"id": seeded.pro_id}
        )
