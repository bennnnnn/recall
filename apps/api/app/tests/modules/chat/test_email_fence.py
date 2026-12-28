from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.models.schemas import EmailDraftUpdate
from app.modules.chat.email_fence import format_email_fence_body, rewrite_email_fence
from app.modules.chat.service import ChatsError, update_message_email
from app.tests.fakes import redis_mock


def test_email_draft_update_treats_blank_to_as_missing() -> None:
    parsed = EmailDraftUpdate(place=0, to="  ", subject="Hi", body="Hello")
    assert parsed.to is None
    assert parsed.subject == "Hi"


def test_format_email_fence_body_matches_mobile_full_text() -> None:
    assert (
        format_email_fence_body(to="a@b.com", subject="Hi", body="Hello")
        == "To: a@b.com\nSubject: Hi\n\nHello"
    )
    assert format_email_fence_body(to=None, subject="Hi", body="Hello") == "Subject: Hi\n\nHello"
    assert format_email_fence_body(to=None, subject=None, body="Hello") == "Hello"


_YES_AND_NO = (
    "**Yes:**\n```email\nSubject: One\n\nFirst\n```\n"
    "**No:**\n```email\nSubject: Two\n\nSecond\n```\n"
)


@pytest.mark.parametrize("place, edited, kept", [(0, "First", "Second"), (1, "Second", "First")])
def test_an_edited_draft_leaves_the_others_as_they_were(place: int, edited: str, kept: str) -> None:
    rewritten = rewrite_email_fence(_YES_AND_NO, place=place, to=None, subject="Mine", body="Done")
    assert rewritten is not None
    assert edited not in rewritten and kept in rewritten
    assert rewritten.count("Subject: Mine\n\nDone\n") == 1


def test_a_draft_that_is_not_there_is_not_rewritten() -> None:
    assert rewrite_email_fence(_YES_AND_NO, place=2, to=None, subject=None, body="Done") is None


@pytest.mark.asyncio
async def test_update_message_email_rewrites_assistant_fence() -> None:
    session = AsyncMock()
    redis = redis_mock()
    user = MagicMock()
    chat_id = uuid4()
    message_id = uuid4()
    message = MagicMock()
    message.role = "assistant"
    message.content = "Here you go.\n```email\nTo: a@b.com\nSubject: Hi\n\nHello\n```\n"

    async def _update(
        _session: object, msg: MagicMock, content: str, *, commit: bool = True
    ) -> MagicMock:
        msg.content = content
        return msg

    with (
        patch("app.modules.chat.service.get_chat", AsyncMock()),
        patch(
            "app.modules.conversation.messages_repository.get_by_id",
            AsyncMock(return_value=message),
        ),
        patch(
            "app.modules.conversation.messages_repository.update_content",
            AsyncMock(side_effect=_update),
        ) as update,
    ):
        result = await update_message_email(
            session,
            redis,
            user,
            chat_id,
            message_id,
            place=0,
            to="b@c.com",
            subject="Bye",
            body="Shorter",
        )

    update.assert_awaited_once()
    assert "To: b@c.com" in result.content
    assert "Subject: Bye" in result.content
    assert "Shorter" in result.content
    assert "Hello" not in result.content


@pytest.mark.asyncio
async def test_update_message_email_rejects_user_role() -> None:
    message = MagicMock()
    message.role = "user"
    message.content = "```email\nTo: a@b.com\nSubject: Hi\n\nHello\n```\n"
    with (
        patch("app.modules.chat.service.get_chat", AsyncMock()),
        patch(
            "app.modules.conversation.messages_repository.get_by_id",
            AsyncMock(return_value=message),
        ),
        pytest.raises(ChatsError) as exc,
    ):
        await update_message_email(
            AsyncMock(),
            AsyncMock(),
            MagicMock(),
            uuid4(),
            uuid4(),
            place=0,
            to="a@b.com",
            subject="Hi",
            body="Hello",
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_update_message_email_requires_email_fence() -> None:
    message = MagicMock()
    message.role = "assistant"
    message.content = "No draft here."
    with (
        patch("app.modules.chat.service.get_chat", AsyncMock()),
        patch(
            "app.modules.conversation.messages_repository.get_by_id",
            AsyncMock(return_value=message),
        ),
        pytest.raises(ChatsError) as exc,
    ):
        await update_message_email(
            AsyncMock(),
            AsyncMock(),
            MagicMock(),
            uuid4(),
            uuid4(),
            place=0,
            to="a@b.com",
            subject="Hi",
            body="Hello",
        )
    assert exc.value.status_code == 400
    assert "email draft" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_update_message_email_404_when_missing() -> None:
    with (
        patch("app.modules.chat.service.get_chat", AsyncMock()),
        patch(
            "app.modules.conversation.messages_repository.get_by_id", AsyncMock(return_value=None)
        ),
        patch(
            "app.modules.chat.service.finalize_registry.wait_for_pending_finalize",
            AsyncMock(),
        ),
        pytest.raises(ChatsError) as exc,
    ):
        await update_message_email(
            AsyncMock(),
            AsyncMock(),
            MagicMock(),
            uuid4(),
            uuid4(),
            place=0,
            to="a@b.com",
            subject="Hi",
            body="Hello",
        )
    assert exc.value.status_code == 404
