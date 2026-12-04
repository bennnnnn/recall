"""Tokens Expo calls invalid are deleted one by one; a failed delete costs only its token."""

from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest
from sqlalchemy.exc import OperationalError

from app.modules.notifications import push


@pytest.mark.asyncio
async def test_a_failed_delete_rolls_back_and_the_next_token_is_still_pruned() -> None:
    session = MagicMock()
    session.rollback = AsyncMock()
    failure = OperationalError("DELETE", {}, Exception("connection dropped"))
    delete = AsyncMock(side_effect=[failure, 1])
    with patch.object(push.push_repo, "delete_by_token", delete):
        await push.prune_invalid_tokens(session, ["ExponentPushToken[a]", "ExponentPushToken[b]"])
    assert delete.await_args_list == [
        call(session, "ExponentPushToken[a]"),
        call(session, "ExponentPushToken[b]"),
    ]
    # The failed statement leaves the session usable for the next delete and the caller.
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_bug_in_a_delete_raises() -> None:
    session = MagicMock()
    session.rollback = AsyncMock()
    with (
        patch.object(push.push_repo, "delete_by_token", AsyncMock(side_effect=TypeError("bad"))),
        pytest.raises(TypeError),
    ):
        await push.prune_invalid_tokens(session, ["ExponentPushToken[a]"])
    session.rollback.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_tokens_deletes_nothing() -> None:
    delete = AsyncMock()
    with patch.object(push.push_repo, "delete_by_token", delete):
        await push.prune_invalid_tokens(MagicMock(), [])
    delete.assert_not_awaited()
