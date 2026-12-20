"""The admin roles' grants cover what the pages read and the link delete writes.

The account page lists a user's shared links through sharing's own query
(``sharing.service.list_shares``), and a reported link is deleted through sharing's own
delete (``sharing.service.delete_share``), whose columns sharing decides. A column added there
would fail production with "permission denied" while every test here, run as the owner,
passed (review of #3148). This holds them, and the link page's own query, to the grants
docs/PRODUCTION.md writes for ``raylem_admin_read`` and ``raylem_admin_links``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy import Column, Delete, TextClause
from sqlalchemy.sql import visitors

from app.modules.admin_console import links
from app.modules.sharing import service as sharing_service

_PRODUCTION = Path(__file__).resolve().parents[6] / "docs" / "PRODUCTION.md"
_GRANT = re.compile(
    r"GRANT SELECT \(([^)]*)\)(, DELETE)?[^;]*?\bON (\w+) TO (raylem_admin_\w+);", re.S
)
# ``table.column`` in a text() query (the link page's own, ``links.LINK_BY_ID``).
_QUALIFIED = re.compile(r"\b([a-z_]+)\.([a-z_]+)\b")


@dataclass
class _Grants:
    select: dict[str, set[str]] = field(default_factory=dict)
    delete: set[str] = field(default_factory=set)

    def ungranted(self, read: set[tuple[str, str]]) -> set[tuple[str, str]]:
        return {
            (table, column) for table, column in read if column not in self.select.get(table, set())
        }


def _grants(role: str) -> _Grants:
    grants = _Grants()
    for columns, deletes, table, grantee in _GRANT.findall(_PRODUCTION.read_text(encoding="utf-8")):
        if grantee != role:
            continue
        grants.select.setdefault(table, set()).update(c.strip() for c in columns.split(","))
        if deletes:
            grants.delete.add(table)
    return grants


def _columns(statement: Any) -> set[tuple[str, str]]:
    if isinstance(statement, TextClause):
        return set(_QUALIFIED.findall(statement.text))
    return {
        (element.table.name, element.name)
        for element in visitors.iterate(statement)
        if isinstance(element, Column)
    }


async def test_the_account_pages_shared_links_read_only_granted_columns() -> None:
    session = MagicMock()
    result = MagicMock()
    result.all.return_value = []
    session.execute = AsyncMock(return_value=result)

    await sharing_service.list_shares(session, uuid4())

    [statement] = [call.args[0] for call in session.execute.await_args_list]
    read = _columns(statement)
    assert read, "the query read no columns: the test no longer sees it"
    assert _grants("raylem_admin_read").ungranted(read) == set()


async def test_deleting_a_reported_link_needs_only_the_links_roles_grants() -> None:
    """Review of #3148: the write path (the link page's own query, then sharing's delete) was
    held to no grant, so a column or a RETURNING sharing added would fail only in production."""
    found = MagicMock()
    found.first.return_value = SimpleNamespace(
        id="AbCdEfGhIjKlMnOpQrStUv",
        title="Rent letter",
        created_at=None,
        user_id=uuid4(),
        email="a@b.c",
    )
    deleted = MagicMock(rowcount=1)
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[found, deleted])
    session.commit = AsyncMock()

    assert await links.delete_link(session, "AbCdEfGhIjKlMnOpQrStUv") is True

    statements = [call.args[0] for call in session.execute.await_args_list]
    assert [type(statement).__name__ for statement in statements] == ["TextClause", "Delete"]
    grants = _grants("raylem_admin_links")
    read = set().union(*(_columns(statement) for statement in statements))
    assert read, "the queries read no columns: the test no longer sees them"
    assert grants.ungranted(read) == set()
    write = statements[1]
    assert isinstance(write, Delete)
    assert getattr(write.table, "name", None) in grants.delete
    assert not write._returning, "a RETURNING reads columns the delete grant does not give"
