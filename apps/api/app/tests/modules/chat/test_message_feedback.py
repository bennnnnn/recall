"""Rating a reply (``chat.service.set_message_feedback``): a rating sent while its reply is
still being finished waits for it after a rollback, and the rollback expires the user's row."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from app.modules.chat import service
from app.modules.chat.finalize import finalize_registry
from app.modules.conversation.messages_repository import RatedMessage


async def test_a_rating_that_waited_for_its_reply_is_still_counted_for_the_user() -> None:
    """The rollback before the wait expires the user's row: their id, read after it, was a
    lazy load the async session refuses, and the ``reply_rated`` event was lost."""
    user_id, chat_id, message_id = uuid4(), uuid4(), uuid4()
    expired = {"now": False}

    class _User:
        @property
        def id(self) -> Any:
            if expired["now"]:
                raise RuntimeError("expired row read after the rollback")
            return user_id

    session = MagicMock()
    session.rollback = AsyncMock(side_effect=lambda: expired.update(now=True))
    reply = MagicMock(role="assistant", model="smart-chat", content="Nairobi.")
    rated = AsyncMock(side_effect=[None, RatedMessage(message=reply, previous=None)])
    record = AsyncMock()
    with (
        patch("app.modules.conversation.history.get_chat", AsyncMock(return_value=MagicMock())),
        patch("app.modules.conversation.service.set_feedback", rated),
        patch.object(finalize_registry, "wait_for_pending_finalize", AsyncMock(return_value=None)),
        patch("app.modules.analytics.service.record_reply_rating", record),
    ):
        message = await service.set_message_feedback(
            session,
            MagicMock(),
            _User(),  # type: ignore[arg-type]
            chat_id,
            message_id,
            "up",
        )

    assert message is reply
    record.assert_awaited_once()
    assert record.await_args is not None
    assert record.await_args.args[1] == user_id
