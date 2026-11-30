"""Migration 0140: the reminder email's columns go, the engagement pushes' come.

Each operation is read here against a recording ``op``; up, down and up again were run on
the local test database.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

_PATH = Path(__file__).resolve().parents[4] / "alembic/versions/0140_engagement_pushes.py"
ENGAGEMENT_COLUMNS = {
    "push_engagement_enabled",
    "engagement_pushed_at",
    "engagement_unanswered",
    "nudge_pushed_at",
    "nudge_prev_pushed_at",
    "nudge_chat_id",
    "nudge_kind",
}


def _migration() -> ModuleType:
    spec = importlib.util.spec_from_file_location("engagement_migration", _PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _recording(monkeypatch: pytest.MonkeyPatch, migration: ModuleType) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        migration,
        "op",
        SimpleNamespace(
            add_column=lambda table, column: calls.append(("add", table, column.name)),
            drop_column=lambda table, column: calls.append(("drop", table, column)),
            create_index=lambda name, table, *_a, **_k: calls.append(("index", table, name)),
            drop_index=lambda name, table_name, **_k: calls.append(("unindex", table_name, name)),
            alter_column=lambda table, column, **_k: calls.append(("alter", table, column)),
            execute=lambda sql: calls.append(("execute", "", str(sql))),
        ),
    )
    return calls


def test_upgrade_drops_the_email_columns_and_adds_the_engagement_ones(monkeypatch):
    migration = _migration()
    assert migration.down_revision == "0139_todo_subtasks"
    calls = _recording(monkeypatch, migration)
    migration.upgrade()
    assert calls[:3] == [
        ("unindex", "todo_items", "ix_todo_email_due"),
        ("drop", "todo_items", "email_sent_at"),
        ("drop", "users", "email_reminders_enabled"),
    ]
    assert {name for kind, table, name in calls if kind == "add" and table == "users"} == (
        ENGAGEMENT_COLUMNS
    )
    assert calls[-1] == ("index", "users", "ix_users_engagement_scan")


def test_downgrade_restores_the_email_columns_and_drops_the_engagement_ones(monkeypatch):
    migration = _migration()
    calls = _recording(monkeypatch, migration)
    migration.downgrade()
    assert calls[0] == ("unindex", "users", "ix_users_engagement_scan")
    assert {name for kind, _table, name in calls if kind == "drop"} == ENGAGEMENT_COLUMNS
    assert ("add", "users", "email_reminders_enabled") in calls
    assert ("add", "todo_items", "email_sent_at") in calls
    assert calls[-1] == ("index", "todo_items", "ix_todo_email_due")
    # An old image's email cycle must not email every existing account's open to-dos at once.
    added = calls.index(("add", "users", "email_reminders_enabled"))
    assert calls[added + 1] == ("alter", "users", "email_reminders_enabled")
    [marked] = [call[2] for call in calls if call[0] == "execute"]
    assert "SET email_sent_at = now()" in marked and "checked = false" in marked


def test_downgrade_adds_the_email_switch_off_for_existing_accounts():
    import sqlalchemy as sa

    migration = _migration()
    seen: dict[str, object] = {}

    def add_column(table: str, column: sa.Column) -> None:
        if column.name == "email_reminders_enabled":
            seen["default"] = getattr(column.server_default, "arg", None)

    migration.op = SimpleNamespace(
        add_column=add_column,
        drop_column=lambda *_a, **_k: None,
        create_index=lambda *_a, **_k: None,
        drop_index=lambda *_a, **_k: None,
        alter_column=lambda *_a, **_k: None,
        execute=lambda *_a, **_k: None,
    )
    migration.downgrade()
    assert str(seen["default"]) == "false"


def test_the_orm_maps_the_engagement_columns_and_not_the_email_ones():
    from app.models.orm import TodoItem, User

    users = set(User.__table__.c.keys())
    assert ENGAGEMENT_COLUMNS <= users
    assert "email_reminders_enabled" not in users
    assert "email_sent_at" not in TodoItem.__table__.c
