"""Review of #3106, round 2 (chat): a question in parts cut off gets no part pictures."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.chat.finalize.finalize_subjects import _check_part_fences
from app.services.text.md_fence_scan import iter_fences
from app.tests.modules.chat.test_question_parts_cards import _BALL, _turn

pytest_plugins = ("app.tests.modules.chat.chat_test_support",)

_REPLY = "**Answer (a)**\n9.81 m/s\n\n**Answer (b)**\nIt takes"


def _state(ctx: Any, *, cancelled: bool) -> Any:
    return SimpleNamespace(ctx=ctx, text=_REPLY, server_text=False, was_cancelled=cancelled)


def _pictures(text: str | None) -> list[str]:
    return [
        fence.lang for fence in iter_fences(text or "") if fence.lang in ("simulation", "graph")
    ]


@pytest.mark.asyncio
async def test_a_cut_off_reply_in_parts_gets_no_part_pictures(stream_offline_io: Any) -> None:
    route = await _turn(_BALL)
    ctx = replace(route.context, instant_reply=None)
    assert _pictures(_check_part_fences(_state(ctx, cancelled=False)))
    assert not _pictures(_check_part_fences(_state(ctx, cancelled=True)))
