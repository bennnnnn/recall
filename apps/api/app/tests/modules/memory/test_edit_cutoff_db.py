"""PostgreSQL: a live pass never reads a line written before the user's last hand edit,
so a deleted fact is not saved again when the chat's read position is gone (pre-launch
review H4). The line that made the edit ("forget …", done before its reply) is still
read."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.models.orm import Chat, Message
from app.modules.memory.extract_backlog import expand_memory_extract_transcript
from app.repositories import users as users_repo
from app.tests.fakes import redis_mock

_T0 = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)


async def _chat_with_lines(session, texts: list[str]):
    user = await users_repo.create(
        session,
        email=f"{uuid4()}@example.com",
        name="Test User",
        avatar_url=None,
        google_sub=str(uuid4()),
    )
    chat = Chat(user_id=user.id, title="t")
    session.add(chat)
    await session.flush()
    rows = []
    for minute, text in enumerate(texts):
        row = Message(
            chat_id=chat.id,
            user_id=user.id,
            role="user",
            content=text,
            created_at=_T0 + timedelta(minutes=minute),
        )
        session.add(row)
        rows.append(row)
    await session.flush()
    return user, chat, rows


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("edited_minute", "own", "read"),
    [
        # No edit: a lost cursor reads the chat's last lines, as before.
        (None, False, ["I'm allergic to peanuts", "what should I cook", "forget my allergy"]),
        # Deleted at 9:01: the line that said it is never read again.
        (1.5, False, ["forget my allergy"]),
        # The forget line itself stamped the edit after it was written: still read.
        (3, True, ["forget my allergy"]),
        (3, False, []),
    ],
)
async def test_a_lost_cursor_never_reads_lines_from_before_the_edit(
    db_session, edited_minute, own, read
):
    user, chat, rows = await _chat_with_lines(
        db_session, ["I'm allergic to peanuts", "what should I cook", "forget my allergy"]
    )
    edited = None if edited_minute is None else _T0 + timedelta(minutes=edited_minute)
    # The cursor is gone (Redis lost it, or its 60 days ran out).
    with patch(
        "app.modules.memory.extract_backlog.get_redis_client",
        MagicMock(return_value=redis_mock(get=None)),
    ):
        lines = await expand_memory_extract_transcript(
            db_session,
            user_id=user.id,
            chat_id=chat.id,
            fallback_transcript="User: I'm allergic to peanuts",
            newer_than=edited,
            own_line_id=rows[-1].id if own else None,
        )

    assert [line.text for line in lines.sources] == read
    if not read:
        # Never the payload's transcript: it predates the edit too.
        assert lines.transcript == ""
