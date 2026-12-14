"""A self question over a store read whole gets the self answer's note from the turn's read.

"whats in your memory about me rn" over three saved facts got no self rules: a store read whole
is never read again for the self read, and four of eight app languages called the chat's own
facts saved (2026-12-14). The prompt keeps the note (``prompt_memory.late_self_note``), the
turn carries it (``stream_context_from_bundle``), and the turn's read adds it beside the line
(``decision.self_answer``), within what is left of the reply's wait for the read.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.readings import begin_turn, keep_for_turn
from app.models.orm import User
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.self_answer import answer_a_self_question
from app.modules.chat.decision.self_read import SELF_READ
from app.modules.chat.prompt.prompt_context import _ContextReads, _load_context_blocks
from app.modules.chat.turn_prep.context import StreamContext
from app.tests.fakes import isolated_settings
from app.tests.modules.memory.test_whole_store_recall import _fact

_NOTE = "SELF NOTE"
_LINE = "whats in your memory about me rn"
_SETTINGS = isolated_settings()


def _kept(odds: float | None, *, delay: float = 0.0) -> None:
    async def read() -> float | None:
        await asyncio.sleep(delay)
        return odds

    begin_turn()
    keep_for_turn(SELF_READ, asyncio.create_task(read()))


def _ctx(*, note: str | None = _NOTE, play: bool = False) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[
            {"role": "system", "content": "rules"},
            {"role": "user", "content": _LINE},
        ],
        run_title=False,
        user_message_content=_LINE,
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan="free")
    ctx.self_note, ctx.play = note, play
    return ctx


def _noted(ctx: StreamContext) -> bool:
    return any(message.get("content") == _NOTE for message in ctx.prompt_messages)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("odds", "note", "play", "added"),
    [
        (0.99, _NOTE, False, True),
        # The read says the line asks nothing about the user.
        (0.01, _NOTE, False, False),
        # The prompt was built with the self rules already, or memory was not read whole.
        (0.99, None, False, False),
        # Play keeps its own prompt.
        (0.99, _NOTE, True, False),
    ],
)
async def test_the_turns_read_adds_the_self_note_beside_the_line(
    odds: float, note: str | None, play: bool, added: bool
) -> None:
    _kept(odds)
    ctx = _ctx(note=note, play=play)
    ctx.live_read = None
    await decide_from_the_read(ctx, _SETTINGS)
    assert _noted(ctx) is added
    if added:
        # Before the user's line, which stays last.
        assert ctx.prompt_messages[-2]["content"] == _NOTE
        assert ctx.prompt_messages[-1]["content"] == _LINE


@pytest.mark.wall_clock
@pytest.mark.asyncio
async def test_the_self_read_adds_no_wait_past_the_reads_deadline() -> None:
    """A late self read is not waited for past the reply's own wait for the turn's read: it
    was waited a fresh live_read_wait_seconds on top of it (review of #3062)."""
    _kept(0.99, delay=5.0)
    settings = isolated_settings(live_read_wait_seconds=5.0)
    ctx = _ctx()
    started = time.monotonic()
    deadline = asyncio.get_running_loop().time() + 0.05
    await answer_a_self_question(ctx, settings, deadline)
    assert time.monotonic() - started < 1.0
    assert not _noted(ctx)
    # One already in is taken whatever the time.
    _kept(0.99)
    await asyncio.sleep(0)
    await answer_a_self_question(ctx, settings, asyncio.get_running_loop().time() - 1.0)
    assert _noted(ctx)


def test_the_turn_carries_the_prompts_self_note() -> None:
    from app.modules.chat.prompt.prompt_builder import PromptStats
    from app.modules.chat.turn_prep import stream_context_from_bundle
    from app.tests.modules.chat.chat_test_support import prompt_bundle

    stats = PromptStats()
    stats.self_note = _NOTE
    ctx = stream_context_from_bundle(
        prompt_bundle(stats=stats),
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        user_message_content=_LINE,
        reserved_tokens=10,
        user=SimpleNamespace(),  # type: ignore[arg-type]
        prior_count=0,
    )
    assert ctx.self_note == _NOTE


@pytest.mark.parametrize("slim", [True, False])
async def test_a_small_store_is_read_whole_and_says_so(fake_redis: Any, slim: bool) -> None:
    """The flag the late note is built on: a store small enough is read whole, never read again
    for the self read, and the blocks say every saved fact is in the block."""
    _kept(0.99)
    store = [_fact("User is 29 years old"), _fact("User works as an accountant")]
    user = SimpleNamespace(
        id=uuid4(), name="Bini", memory_enabled=True, memory_include_sensitive=False
    )
    with (
        patch("app.modules.memory.repository.list_for_user", AsyncMock(return_value=store)),
        patch("app.gateways.embedding_gateway.get_or_embed_query", AsyncMock(return_value=None)),
        patch.object(_ContextReads, "todos_section", AsyncMock(return_value=None)),
        patch.object(_ContextReads, "attachment_rag_block", AsyncMock(return_value="")),
    ):
        blocks = await _load_context_blocks(
            user,  # type: ignore[arg-type]
            uuid4(),
            _SETTINGS,
            chat=None,
            query_text=_LINE,
            recent_limit=20,
            slim_context=slim,
            client_timezone=None,
            load_memory=True,
            memory_scope="ambient",
            recent_messages=[],
        )
    assert blocks.memory_whole
    assert not blocks.about_self
    assert "User is 29 years old" in blocks.memory_block
