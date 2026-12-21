"""Old opt-outs survive both directions of the notification preference migration."""

import importlib.util
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_split_preferences_round_trip(monkeypatch):
    root = Path(__file__).resolve().parents[4]
    path = root / "alembic/versions/0153_split_push_preferences.py"
    spec = importlib.util.spec_from_file_location("split_push_preferences", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with sa.create_engine("sqlite://").begin() as connection:
        execute = connection.exec_driver_sql
        execute("CREATE TABLE users (id INTEGER PRIMARY KEY, push_engagement_enabled BOOLEAN)")
        execute("INSERT INTO users VALUES (1, false), (2, true), (3, true)")
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        migration.upgrade()
        execute("INSERT INTO users (id, push_engagement_enabled) VALUES (4, true)")
        assert execute("SELECT push_answers_enabled FROM users ORDER BY id").scalars().all() == [
            False,
            True,
            True,
            True,
        ]
        execute("UPDATE users SET push_answers_enabled = false WHERE id = 2")
        execute("UPDATE users SET push_engagement_enabled = false WHERE id = 3")
        migration.downgrade()
        old = execute("SELECT push_engagement_enabled FROM users ORDER BY id").scalars()
        assert old.all() == [False, False, False, True]
        migration.upgrade()
        new = execute("SELECT push_answers_enabled FROM users ORDER BY id").scalars()
        assert new.all() == [False, False, False, True]


def test_answer_delivery_and_export_respect_each_preference():
    from itertools import product

    from app.models.orm import User
    from app.modules.account.export import _user_payload
    from app.modules.notifications.engagement import _reaches

    for master, answers, suggestions in product((True, False), repeat=3):
        user = User(
            push_notifications_enabled=master,
            push_answers_enabled=answers,
            push_engagement_enabled=suggestions,
        )
        assert _reaches(user) == (master and answers)
        profile = _user_payload(user)
        assert profile["push_answers_enabled"] is answers
        assert profile["push_suggestions_enabled"] is suggestions
        assert profile["push_engagement_enabled"] is (answers or suggestions)
