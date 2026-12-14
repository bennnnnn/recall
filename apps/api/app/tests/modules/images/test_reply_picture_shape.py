"""The shape a reply's picture asks for reaches the provider (review of #3045)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import AsyncMock, MagicMock, patch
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


@pytest.mark.asyncio
async def test_the_drawing_asks_the_provider_for_the_shape() -> None:
    @asynccontextmanager
    async def slot(*_args: Any, **_kwargs: Any) -> Any:
        yield SimpleNamespace(spend=MagicMock())

    stored = SimpleNamespace(image=SimpleNamespace(attachment_id=uuid4()))
    generate = AsyncMock(return_value=stored)

    @asynccontextmanager
    async def session() -> Any:
        yield SimpleNamespace(commit=AsyncMock())

    user = cast("User", SimpleNamespace(id=uuid4()))
    with (
        patch.object(
            reply_picture.generation,
            "_authorize_generation",
            AsyncMock(return_value=(MagicMock(), [], MagicMock())),
        ),
        patch.object(reply_picture.generation, "_ReservedQuota", slot),
        patch.object(reply_picture.generation, "_generate_and_store", generate),
        patch.object(reply_picture, "SessionLocal", session),
        patch.object(reply_picture.attachments_service, "add_server_images", AsyncMock()),
        patch.object(reply_picture.quota_service, "record_global_spend", AsyncMock()),
    ):
        await reply_picture.draw_unlinked(
            Settings(), user=user, chat_id=uuid4(), prompt="a cat", aspect_ratio="9:16"
        )
    assert generate.await_args is not None
    assert generate.await_args.kwargs["aspect_ratio"] == "9:16"
