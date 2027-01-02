"""One list of dislike reasons and one note limit: the API's type, the table's check, its
migration and the phone's reasons sheet (a code or a length on one side only would be refused
after the user was thanked)."""

import re
from pathlib import Path
from typing import get_args

from sqlalchemy import CheckConstraint, Table

from app.models.orm import Message
from app.models.schemas.chats import FEEDBACK_NOTE_MAX_CHARS
from app.models.schemas.common import MessageFeedbackReason
from app.tests.architecture.boundary_support import MOBILE_ROOT

_MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "alembic"
    / "versions"
    / "0148_message_feedback_reasons.py"
)


_REASONS_MIGRATION = _MIGRATION.with_name("0159_feedback_other.py")
_PHONE = MOBILE_ROOT / "features" / "chat" / "model" / "replyFeedback.ts"


def _phone_codes() -> set[str]:
    source = _PHONE.read_text(encoding="utf-8")
    found = re.search(r"export const FEEDBACK_REASONS[^=]*=\s*\[(.*?)\];", source, re.DOTALL)
    assert found, f"no FEEDBACK_REASONS list in {_PHONE}"
    return set(re.findall(r'"([a-z_]+)"', found.group(1)))


def _codes(sql: str) -> set[str]:
    return set(re.findall(r"'(\w+)'", sql))


def test_the_reason_check_holds_the_api_codes() -> None:
    table = Message.__table__
    assert isinstance(table, Table)
    (check,) = [
        constraint
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
        and constraint.name == "ck_messages_feedback_reasons"
    ]
    codes = set(get_args(MessageFeedbackReason))
    assert _codes(str(check.sqltext)) == codes
    assert _codes(_REASONS_MIGRATION.read_text().split("_REASONS = ")[1].splitlines()[0]) == codes
    assert _phone_codes() == codes


def test_the_note_limit_is_one_number() -> None:
    """The phone's field stops where the API and the table's check refuse."""
    table = Message.__table__
    assert isinstance(table, Table)
    (check,) = [
        constraint
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
        and constraint.name == "ck_messages_feedback_note"
    ]
    assert f"AND {FEEDBACK_NOTE_MAX_CHARS}" in str(check.sqltext)
    assert f"AND {FEEDBACK_NOTE_MAX_CHARS})" in _MIGRATION.read_text()
    found = re.search(r"export const FEEDBACK_NOTE_MAX_CHARS = (\d+);", _PHONE.read_text("utf-8"))
    assert found and int(found.group(1)) == FEEDBACK_NOTE_MAX_CHARS
