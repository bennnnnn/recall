"""The to-do reminder email is gone: push notifications took its place (2026-11-28).

Welcome and Pro receipt emails stay; nothing else of the reminder email may come back.
"""

from __future__ import annotations

import importlib
import re

import pytest

from app.core.config import Settings
from app.models.schemas import UserOut, UserUpdate
from app.modules.notifications.email_copy import TEMPLATES

from .boundary_support import APP_ROOT, MOBILE_ROOT

_LEFTOVER = re.compile(
    r"email_reminders?_|reminder_email|send_todo_reminder|build_todo_reminder|email_sent_at"
    r"|EMAIL_REMINDERS|mark_reminder_emailed|TodoEmailSnapshot|emailReminders"
)
# The phone's own code (not node_modules or a native build).
_MOBILE_SOURCES = ("app", "components", "contexts", "features", "hooks", "lib", "ui")
# The migrations that made and dropped the columns name them, as do their tests and the
# list of retired module names.
_ALLOWED = (
    "alembic/versions/",
    "tests/architecture/test_reminder_email_removed.py",
    "tests/modules/notifications/test_engagement_migration.py",
    "tests/services/test_domain_package_seams.py",
)


@pytest.mark.parametrize(
    "module",
    [
        "app.background.email_reminder_scheduler",
        "app.modules.notifications.reminder_email",
        "app.modules.todos.email_repository",
    ],
)
def test_the_reminder_email_modules_are_gone(module: str) -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(module)


def test_no_reminder_email_template_setting_or_field_is_left() -> None:
    assert set(TEMPLATES) == {"welcome", "receipt"}
    settings = Settings.model_fields
    assert "email_reminders_scheduler_enabled" not in settings
    assert "email_reminder_sends_per_second" not in settings
    assert "email_reminders_enabled" not in UserOut.model_fields
    assert "email_reminders_enabled" not in UserUpdate.model_fields
    assert "email_reminders_available" not in UserOut.model_computed_fields


def test_no_code_names_the_reminder_email() -> None:
    roots = [APP_ROOT, APP_ROOT.parent / "alembic"]
    roots += [MOBILE_ROOT / name for name in _MOBILE_SOURCES]
    found = []
    for root in roots:
        for path in root.rglob("*"):
            if path.suffix not in {".py", ".ts", ".tsx", ".json"}:
                continue
            relative = path.as_posix()
            if any(allowed in relative for allowed in _ALLOWED):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if _LEFTOVER.search(text) or "settings.email_reminders" in text:
                found.append(str(path))
    assert found == []
