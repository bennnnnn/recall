"""PostgreSQL: a live pass never reads a line written before the user's last hand edit,
so a deleted fact is not saved again when the chat's read position is gone (pre-launch
review H4). A chat "forget …" stamps the edit just before its own line: that line is still
read, and the "remember …" line before it never is, not even by the remember turn's own
pass when it gave way to the forget and ran again (pre-launch test S7)."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Chat, Message, User
from app.modules.account import lifecycle
from app.modules.conversation.history_rag import learned_after
from app.modules.memory import extraction_workflow
from app.modules.memory import repository as memories_repo
from app.modules.memory.extract_backlog import expand_memory_extract_transcript
from app.repositories import users as users_repo
from app.tests.fakes import isolated_settings, redis_mock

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
    ("edited_minute", "read"),
    [
        # No edit: a lost cursor reads the chat's last lines, as before.
        (None, ["I'm allergic to peanuts", "what should I cook", "forget my allergy"]),
        # Deleted at 9:01: the line that said it is never read again.
        (1.5, ["forget my allergy"]),
        # A chat forget stamps just before its own line: that line is read, none before.
        (2 - 1e-8, ["forget my allergy"]),
        # A hand edit after every line: none is read, the turn's own included.
        (3, []),
    ],
)
async def test_a_lost_cursor_never_reads_lines_from_before_the_edit(
    db_session, edited_minute, read
):
    user, chat, _rows = await _chat_with_lines(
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
        )

    assert [line.text for line in lines.sources] == read
    if not read:
        # Never the payload's transcript: it predates the edit too.
        assert lines.transcript == ""


@pytest.mark.asyncio
async def test_the_remember_pass_that_gave_way_to_a_forget_never_reads_its_line_again(
    db_session,
):
    """S7's race: the "remember …" turn's pass gave way to "forget that" (or had not run),
    the forget found nothing saved and stamped its cut-off, and the pass ran again with its
    cursor where it was. It reads the forget line alone: the fact is never saved."""
    user, chat, rows = await _chat_with_lines(
        db_session,
        [
            "remember that I am studying for my grade 12 national exam in June",
            "forget that I am studying for the national exam",
        ],
    )
    await memories_repo.note_manual_edit(
        db_session, user.id, at=rows[-1].created_at - timedelta(microseconds=1)
    )
    await db_session.flush()
    await db_session.refresh(user)
    with patch(
        "app.modules.memory.extract_backlog.get_redis_client",
        MagicMock(return_value=redis_mock(get=None)),
    ):
        lines = await expand_memory_extract_transcript(
            db_session,
            user_id=user.id,
            chat_id=chat.id,
            fallback_transcript="User: remember that I am studying for my grade 12 exam",
            newer_than=user.memory_edited_at,
        )
    assert [line.text for line in lines.sources] == [rows[-1].content]


@pytest.mark.asyncio
async def test_a_forgets_cutoff_never_moves_a_later_edit_back(db_session):
    user, _chat, rows = await _chat_with_lines(db_session, ["a", "b"])
    later = _T0 + timedelta(hours=1)
    await memories_repo.note_manual_edit(db_session, user.id, at=later)
    await memories_repo.note_manual_edit(db_session, user.id, at=rows[0].created_at)
    await db_session.flush()
    edited = await db_session.scalar(select(User.memory_edited_at).where(User.id == user.id))
    assert edited == later


@pytest.mark.asyncio
async def test_what_was_said_while_memory_was_off_is_not_read_once_it_is_on(db_session):
    """Off means no learning: the lines wait past the cursor, and turning memory on read them."""
    user, chat, _rows = await _chat_with_lines(db_session, ["I'm moving to Oslo"])
    settings = isolated_settings()
    edited = _T0 - timedelta(days=1)
    await memories_repo.note_manual_edit(db_session, user.id, at=edited)
    off = await lifecycle.update_account(db_session, user, settings, {"memory_enabled": False})
    assert off.memory_on_since is None and learned_after(off) == edited
    on = await lifecycle.update_account(db_session, off, settings, {"memory_enabled": True})
    with patch(
        "app.modules.memory.extract_backlog.get_redis_client",
        MagicMock(return_value=redis_mock(get=None)),
    ):
        lines = await expand_memory_extract_transcript(
            db_session,
            user_id=user.id,
            chat_id=chat.id,
            fallback_transcript="User: I'm moving to Oslo",
            newer_than=learned_after(on),
        )
    assert on.memory_on_since is not None and lines.transcript == ""
    # Not a hand edit: a fact the user wrote keeps recheck's protection (``edited_by_hand``).
    assert on.memory_edited_at == edited
    # Already on: another change moves no stamp.
    before = on.memory_on_since
    again = await lifecycle.update_account(
        db_session, on, settings, {"memory_enabled": True, "job": "Baker"}
    )
    assert again.memory_on_since == before


@pytest.mark.asyncio
async def test_a_message_saved_while_the_switch_waits_on_a_photo_is_not_learned(db_session):
    """One change turns memory on and sets a photo: memory is still off while it is claimed."""
    user, _chat, rows = await _chat_with_lines(db_session, ["I'm moving to Oslo"])
    settings = isolated_settings()
    off = await lifecycle.update_account(db_session, user, settings, {"memory_enabled": False})

    async def claimed(*_args: object) -> bool:
        await asyncio.sleep(0.05)
        rows[0].created_at = datetime.now(UTC)
        await db_session.flush()
        return True

    with patch.object(lifecycle.attachments_service, "claim_profile_photo", claimed):
        on = await lifecycle.update_account(
            db_session,
            off,
            settings,
            {"memory_enabled": True, "avatar_url": f"/attachments/{uuid4()}/file"},
        )
    await db_session.refresh(rows[0])
    assert on.memory_on_since > rows[0].created_at


@pytest.mark.asyncio
async def test_a_second_switch_on_that_waited_moves_no_stamp(db_session):
    """Both changes found memory off; the other turned it on while this one waited on its
    photo. What was said in between was said with memory on (review of #3220)."""
    user, _chat, _rows = await _chat_with_lines(db_session, ["hello"])
    settings = isolated_settings()
    off = await lifecycle.update_account(db_session, user, settings, {"memory_enabled": False})

    async def claimed(*_args: object) -> bool:
        await db_session.execute(
            update(User)
            .where(User.id == user.id)
            .values(memory_enabled=True, memory_on_since=_T0)
            .execution_options(synchronize_session=False)
        )
        return True

    with patch.object(lifecycle.attachments_service, "claim_profile_photo", claimed):
        on = await lifecycle.update_account(
            db_session,
            off,
            settings,
            {"memory_enabled": True, "avatar_url": f"/attachments/{uuid4()}/file"},
        )
    assert on.memory_enabled and on.memory_on_since == _T0


@pytest.mark.asyncio
@pytest.mark.parametrize("from_history", [False, True])
async def test_the_pass_itself_drops_lines_said_while_memory_was_off(db_session, from_history):
    user, chat, _rows = await _chat_with_lines(db_session, ["I'm moving to Oslo", "I love chess"])
    user.memory_on_since = _T0 + timedelta(seconds=30)  # between the two lines
    await db_session.flush()

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield db_session

    with (
        patch.object(extraction_workflow, "SessionLocal", session),
        patch(
            "app.modules.memory.extract_backlog.get_redis_client",
            MagicMock(return_value=redis_mock(get=None)),
        ),
    ):
        read = await extraction_workflow._read_pass_input(
            user.id, chat.id, "User: I love chess", from_history=from_history
        )
    assert read is not None
    assert "chess" in read.read.transcript and "Oslo" not in read.read.transcript
