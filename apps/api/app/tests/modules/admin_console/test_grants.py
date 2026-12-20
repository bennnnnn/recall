"""The read-only role's grants cover what sharing reads for the account page.

The account page lists a user's shared links through sharing's own query
(``sharing.service.list_shares``), whose columns sharing decides. A column added there would
fail the production page with "permission denied" while every test here, run as the owner,
passed (review of #3148). This holds that query to the grant docs/PRODUCTION.md writes.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy import Column
from sqlalchemy.sql import visitors

from app.modules.sharing import service as sharing_service

_PRODUCTION = Path(__file__).resolve().parents[6] / "docs" / "PRODUCTION.md"
_GRANT = re.compile(r"GRANT SELECT \(([^)]*)\)[^;]*?\bON (\w+) TO raylem_admin_read;", re.S)


def _read_grants() -> dict[str, set[str]]:
    granted: dict[str, set[str]] = {}
    for columns, table in _GRANT.findall(_PRODUCTION.read_text(encoding="utf-8")):
        granted.setdefault(table, set()).update(c.strip() for c in columns.split(","))
    return granted


async def test_the_account_pages_shared_links_read_only_granted_columns() -> None:
    session = MagicMock()
    result = MagicMock()
    result.all.return_value = []
    session.execute = AsyncMock(return_value=result)

    await sharing_service.list_shares(session, uuid4())

    [statement] = [call.args[0] for call in session.execute.await_args_list]
    read = {
        (element.table.name, element.name)
        for element in visitors.iterate(statement)
        if isinstance(element, Column)
    }
    granted = _read_grants()
    assert read, "the query read no columns: the test no longer sees it"
    assert {
        (table, column) for table, column in read if column not in granted.get(table, set())
    } == set()
