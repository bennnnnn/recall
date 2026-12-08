"""Tests for chat's messages repository with mocked AsyncSession."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest


@pytest.mark.asyncio
async def test_create_message(fake_session):
    """create should add, commit, refresh, and return the message."""
    from app.modules.conversation.messages_repository import create

    chat_id = uuid4()
    user_id = uuid4()

    _ = await create(
        fake_session,
        chat_id=chat_id,
        user_id=user_id,
        role="user",
        content="Hello",
        model="free-chat",
    )

    fake_session.add.assert_called_once()
    fake_session.commit.assert_awaited_once()
    fake_session.refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_count_for_chat(fake_session):
    """count_for_chat should return the count of messages."""
    from app.modules.conversation.messages_repository import count_for_chat

    chat_id = uuid4()
    mock_result = MagicMock()
    mock_result.scalar_one.return_value = 5
    fake_session.execute.return_value = mock_result

    result = await count_for_chat(fake_session, chat_id)

    assert result == 5
    fake_session.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_last_user(fake_session):
    """get_last_user should return the most recent user message."""
    from app.modules.conversation.messages_repository import get_last_user

    chat_id = uuid4()
    mock_message = MagicMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_message
    fake_session.execute.return_value = mock_result

    result = await get_last_user(fake_session, chat_id)

    assert result is mock_message
    fake_session.execute.assert_awaited_once()


@pytest.mark.asyncio
async def test_set_feedback(fake_session):
    """set_feedback should update the feedback field of a message."""
    from app.modules.conversation.messages_repository import set_feedback

    msg_id = uuid4()
    chat_id = uuid4()
    mock_message = MagicMock(role="assistant")
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_message
    fake_session.execute.return_value = mock_result

    result = await set_feedback(fake_session, msg_id, chat_id, "like")

    assert result is not None and result.message is mock_message
    assert mock_message.feedback == "like"
    fake_session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_set_feedback_locks_the_row_it_reads(fake_session):
    """Of the thumb's PATCH and the sheet's Submit at once, the second must read the rating
    the first saved, or both count the dislike: the read takes the row's lock."""
    from app.modules.conversation.messages_repository import set_feedback

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = MagicMock(role="assistant", feedback=None)
    fake_session.execute.return_value = mock_result

    await set_feedback(fake_session, uuid4(), uuid4(), "down")

    statement = fake_session.execute.await_args.args[0]
    assert statement._for_update_arg is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "saved, feedback, reasons, note, kept",
    [
        ("down", "down", ["wrong"], None, (["wrong"], None)),
        ("down", "down", ["wrong", "unsafe"], "Made up", (["wrong", "unsafe"], "Made up")),
        # A note alone replaces what the sheet saved before: Submit sends its whole answer.
        ("down", "down", None, "Made up", (None, "Made up")),
        # The thumb's own PATCH landing after Submit's: the reasons and note stay.
        ("down", "down", None, None, (["too_long"], "Too much")),
        # A down on a reply that was not down starts with none.
        ("up", "down", None, None, (None, None)),
        # Any other rating clears both.
        ("down", "up", None, None, (None, None)),
        ("down", None, None, None, (None, None)),
    ],
)
async def test_set_feedback_keeps_reasons_and_a_note_only_with_a_thumbs_down(
    fake_session, saved, feedback, reasons, note, kept
):
    """Reasons and a note go with a thumbs down and stay through a plain down; any other
    rating clears them."""
    from app.modules.conversation.messages_repository import set_feedback

    mock_message = MagicMock(
        role="assistant", feedback=saved, feedback_reasons=["too_long"], feedback_note="Too much"
    )
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_message
    fake_session.execute.return_value = mock_result

    await set_feedback(fake_session, uuid4(), uuid4(), feedback, reasons, note)

    assert mock_message.feedback == feedback
    assert (mock_message.feedback_reasons, mock_message.feedback_note) == kept


@pytest.mark.asyncio
async def test_set_feedback_leaves_a_user_message_unrated(fake_session):
    """Only a reply is rated: a user message comes back unchanged and nothing is written."""
    from app.modules.conversation.messages_repository import set_feedback

    mock_message = MagicMock(role="user", feedback=None)
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = mock_message
    fake_session.execute.return_value = mock_result

    result = await set_feedback(fake_session, uuid4(), uuid4(), "up")

    assert result == (mock_message, None)
    assert mock_message.feedback is None
    fake_session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_rating_a_user_message_is_refused(fake_session, fake_redis):
    from app.modules.chat.service import ChatsError, set_message_feedback

    message = MagicMock(role="user", feedback=None)
    result = MagicMock()
    result.scalar_one_or_none.return_value = message
    fake_session.execute.return_value = result

    with pytest.raises(ChatsError) as refused:
        await set_message_feedback(
            fake_session, fake_redis, MagicMock(id=uuid4()), uuid4(), uuid4(), "up"
        )
    assert refused.value.status_code == 422
    assert message.feedback is None


@pytest.mark.parametrize(
    "body, reasons, note",
    [
        # An older app's body: no reasons.
        ({"feedback": "down"}, None, None),
        ({"feedback": "down", "reasons": ["too_long"]}, ["too_long"], None),
        ({"feedback": "down", "reasons": ["wrong", "unclear"]}, ["wrong", "unclear"], None),
        # A repeat is dropped, the order given kept.
        (
            {"feedback": "down", "reasons": ["unclear", "wrong", "unclear"]},
            ["unclear", "wrong"],
            None,
        ),
        ({"feedback": "down", "note": "  It made up a date. "}, None, "It made up a date."),
        (
            {"feedback": "down", "reasons": ["wrong"], "note": "Wrong year"},
            ["wrong"],
            "Wrong year",
        ),
        # A blank note is none.
        ({"feedback": "down", "note": "   \n "}, None, None),
        ({"feedback": "down", "note": "x" * 500}, None, "x" * 500),
        ({"feedback": None}, None, None),
    ],
)
def test_a_feedback_body_keeps_its_reasons_and_note(body, reasons, note):
    from app.models.schemas.chats import FeedbackUpdate

    update = FeedbackUpdate.model_validate(body)
    assert (update.reasons, update.note) == (reasons, note)


@pytest.mark.parametrize(
    "body",
    [
        {"feedback": "up", "reasons": ["wrong"]},
        {"feedback": None, "reasons": ["wrong"]},
        {"feedback": "up", "note": "Nice"},
        {"feedback": None, "note": "Nice"},
        {"feedback": "down", "reasons": []},
        {"feedback": "down", "reasons": ["I hated it"]},
        # "Something else" gave way to the note.
        {"feedback": "down", "reasons": ["other"]},
        {"feedback": "down", "note": "x" * 501},
    ],
)
def test_a_feedback_body_is_refused(body):
    from pydantic import ValidationError

    from app.models.schemas.chats import FeedbackUpdate

    with pytest.raises(ValidationError):
        FeedbackUpdate.model_validate(body)


def _rated_reply(fake_session: MagicMock, feedback: str | None = "down") -> MagicMock:
    message = MagicMock(role="assistant", feedback=feedback, feedback_reasons=None)
    message.feedback_note = None
    message.model, message.content = "free-chat", "Hi"
    result = MagicMock()
    result.scalar_one_or_none.return_value = message
    fake_session.execute.return_value = result
    return message


async def _rate(
    fake_session: MagicMock,
    fake_redis: Any,
    feedback: str | None,
    reasons: list[str] | None = None,
    note: str | None = None,
) -> tuple[Any, AsyncMock]:
    """One PATCH through the service: the reply as saved, and its analytics call."""
    from app.modules.chat.service import set_message_feedback

    with patch("app.modules.analytics.service.record_reply_rating", AsyncMock()) as record:
        saved = await set_message_feedback(
            fake_session,
            fake_redis,
            MagicMock(id=uuid4()),
            uuid4(),
            uuid4(),
            feedback,
            reasons,
            note,
        )
    return saved, record


@pytest.mark.asyncio
async def test_dislike_reasons_are_saved_and_counted(fake_session, fake_redis):
    """The thumb already saved the down: Submit counts its reasons, not the rating again."""
    _rated_reply(fake_session)
    saved, record = await _rate(
        fake_session, fake_redis, "down", ["unsafe", "wrong"], "It told me to mix bleach"
    )
    assert saved.feedback_reasons == ["unsafe", "wrong"]
    assert saved.feedback_note == "It told me to mix bleach"
    assert record.await_args.kwargs["reasons"] == ["unsafe", "wrong"]
    assert record.await_args.kwargs["rated"] is False
    # The note is the user's words: analytics never gets them.
    assert "bleach" not in str(record.await_args)


@pytest.mark.asyncio
async def test_a_note_alone_after_the_thumb_is_saved_and_not_counted(fake_session, fake_redis):
    """The thumb's own PATCH counted the rating; a note's words are never counted."""
    _rated_reply(fake_session)
    saved, record = await _rate(fake_session, fake_redis, "down", None, "Too slow")
    assert (saved.feedback_reasons, saved.feedback_note) == (None, "Too slow")
    record.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_note_alone_counts_the_dislike_the_failed_thumb_did_not(fake_session, fake_redis):
    """The thumb's PATCH failed: the sheet's Submit is the request that saves the down."""
    _rated_reply(fake_session, feedback=None)
    saved, record = await _rate(fake_session, fake_redis, "down", None, "Too slow")
    assert (saved.feedback, saved.feedback_note) == ("down", "Too slow")
    assert record.await_args.kwargs["rated"] is True
    assert record.await_args.kwargs["reasons"] is None
    assert "Too slow" not in str(record.await_args)


@pytest.mark.parametrize("submit_first", [False, True])
@pytest.mark.asyncio
async def test_a_dislike_is_counted_once_whichever_request_lands_first(
    fake_session, fake_redis, submit_first
):
    """The thumb's PATCH and the sheet's Submit, in either order: the rating once, by the
    request that changed it, and each reason once."""
    message = _rated_reply(fake_session, feedback=None)
    thumb: tuple[str, list[str] | None] = ("down", None)
    submit: tuple[str, list[str] | None] = ("down", ["wrong", "too_long"])
    first, second = (submit, thumb) if submit_first else (thumb, submit)
    calls = []
    for feedback, reasons in (first, second):
        _, record = await _rate(fake_session, fake_redis, feedback, reasons)
        calls.append(record.await_args.kwargs if record.await_args else None)

    rated = [call["rated"] for call in calls if call and call["rated"]]
    counted_reasons = [r for call in calls if call for r in call["reasons"] or ()]
    assert len(rated) == 1
    assert counted_reasons == ["wrong", "too_long"]
    assert (message.feedback, message.feedback_reasons) == ("down", ["wrong", "too_long"])


@pytest.mark.asyncio
async def test_a_cleared_rating_is_counted_and_a_repeat_is_not(fake_session, fake_redis):
    _rated_reply(fake_session, feedback="up")
    _, record = await _rate(fake_session, fake_redis, None)
    assert record.await_args.kwargs["rated"] is True
    _, record = await _rate(fake_session, fake_redis, None)
    record.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_content(fake_session):
    from app.modules.conversation.messages_repository import update_content

    mock_message = MagicMock()
    result = await update_content(fake_session, mock_message, "new body")

    assert result is mock_message
    assert mock_message.content == "new body"
    fake_session.commit.assert_awaited_once()
    fake_session.refresh.assert_awaited_once_with(mock_message)


@pytest.mark.asyncio
async def test_list_user_contents_since_sql_is_user_only():
    from sqlalchemy.dialects import postgresql

    from app.modules.conversation.messages_repository import list_user_contents_since

    session = AsyncMock()
    captured: dict = {}

    async def _capture(stmt):
        captured["stmt"] = stmt
        result = MagicMock()
        result.scalars.return_value = MagicMock(all=MagicMock(return_value=[]))
        return result

    session.execute = _capture
    await list_user_contents_since(session, uuid4(), limit=12)

    compiled = captured["stmt"].compile(dialect=postgresql.dialect())
    sql = str(compiled).lower()
    assert "role" in sql
    assert "user" in sql


# ── messages.count_for_chat — SQL scalar path ─────────────────────────────────


@pytest.mark.asyncio
async def test_count_for_chat_uses_scalar():
    from unittest.mock import MagicMock

    from app.modules.conversation import messages_repository as messages_repo

    session = AsyncMock()
    # scalar_one is a sync call on the execute result
    result_mock = MagicMock()
    result_mock.scalar_one.return_value = 42
    session.execute.return_value = result_mock

    count = await messages_repo.count_for_chat(session, uuid4())

    assert count == 42
    session.execute.assert_awaited_once()
    result_mock.scalar_one.assert_called_once()
