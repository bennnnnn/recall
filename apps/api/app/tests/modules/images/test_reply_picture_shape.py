"""The shape a reply's picture asks for reaches the provider (review of #3045)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.images import reply_picture

if TYPE_CHECKING:
    from app.models.orm import User


@pytest.mark.asyncio
async def test_start_hands_the_shape_to_the_drawing() -> None:
    drawn = AsyncMock(return_value=uuid4())
    user = cast("User", SimpleNamespace(id=uuid4(), locale="en", plan="pro"))
    with patch.object(reply_picture, "draw_unlinked", drawn):
        picture = reply_picture.ReplyPicture.start(
            Settings(), user=user, chat_id=uuid4(), prompt="a cat", aspect_ratio="9:16"
        )
        assert picture._task is not None
        await picture._task
    assert drawn.await_args is not None
    assert drawn.await_args.kwargs["aspect_ratio"] == "9:16"
