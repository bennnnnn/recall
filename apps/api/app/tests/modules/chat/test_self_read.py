"""A line the self read says asks what Recall knows about the user reads every saved fact.

Live chat, 2026-12-03: "hiii. what do u know about me so far", "what else do you have saved
about me? list it", "what do you remember about me right now" and "what else. like school,
my job, my family" each missed the phrase rule and read the few facts nearest their words:
the replies said "only your name and plan" over 22 saved facts, and "no family details" with
a brother saved. The Decider reads the line; the memory read takes every fact on its yes.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.readings import begin_turn, keep_for_turn
from app.modules.chat.decision.self_read import (
    SELF_READ,
    asks_about_self,
    start_self_read,
)
from app.modules.chat.prompt.prompt_context import (
    _ContextReads,
    _load_context_blocks,
    _PromptContextBlocks,
)
from app.tests.modules.memory.test_whole_store_recall import _fact

# maya's store: more facts than a question reads, her brother among the last.
_STORE = [
    *(_fact(f"User has saved fact number {n} about volleyball") for n in range(20)),
    _fact("User's little brother has asthma and is 11 years old"),
    _fact("User works at a bakery on weekends", type_="profile"),
]


def _user() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(), name="Maya", memory_enabled=True, memory_include_sensitive=False
    )


def _kept(odds: float | None, *, delay: float = 0.0) -> None:
    async def read() -> float | None:
        await asyncio.sleep(delay)
        return odds

    begin_turn()
    keep_for_turn(SELF_READ, asyncio.create_task(read()))


@pytest.mark.parametrize(("odds", "asks"), [(0.99, True), (0.5, True), (0.1, False)])
async def test_the_read_says_whether_the_line_asks(odds: float, asks: bool) -> None:
    _kept(odds)
    assert await asks_about_self(Settings()) is asks


async def test_no_read_or_a_late_one_says_no() -> None:
    begin_turn()
    assert await asks_about_self(Settings()) is False
    _kept(0.99, delay=1.0)
    assert await asks_about_self(Settings(live_read_wait_seconds=0.05)) is False


@pytest.mark.parametrize(
    ("settings", "memory_on", "text"),
    [
        (Settings(live_read_enabled=False), True, "what do u know about me"),
        (Settings(), False, "what do u know about me"),
        (Settings(), True, "  "),
    ],
)
async def test_no_read_starts_without_the_read_memory_or_a_line(
    settings: Settings, memory_on: bool, text: str
) -> None:
    begin_turn()
    assert start_self_read(settings, text, earlier=[], memory_on=memory_on) is None


async def _blocks(line: str, *, slim: bool) -> _PromptContextBlocks:
    with (
        patch("app.modules.memory.repository.list_for_user", AsyncMock(return_value=_STORE)),
        patch(
            "app.gateways.embedding_gateway.get_or_embed_query",
            AsyncMock(return_value=None),
        ),
        patch.object(_ContextReads, "todos_section", AsyncMock(return_value=None)),
        patch(
            "app.modules.conversation.history_rag.embed_query_for_prompt",
            AsyncMock(return_value=[0.5, 0.5]),
        ) as history,
        patch.object(_ContextReads, "attachment_rag_block", AsyncMock(return_value="")),
    ):
        blocks = await _load_context_blocks(
            _user(),  # type: ignore[arg-type]
            uuid4(),
            Settings(),
            chat=None,
            query_text=line,
            recent_limit=20,
            slim_context=slim,
            client_timezone=None,
            load_memory=True,
            memory_scope="ambient",
            recent_messages=[],
        )
    # The past chats a phrase-rule self question reads, on the read's yes too.
    assert history.await_count == (1 if blocks.about_self else 0)
    return blocks


@pytest.mark.parametrize("slim", [True, False])
async def test_a_yes_reads_every_saved_fact(fake_redis, slim: bool) -> None:
    _kept(0.99)
    blocks = await _blocks("what else. like school, my job, my family", slim=slim)
    assert blocks.about_self
    for fact in _STORE:
        assert fact.text in blocks.memory_block
    assert blocks.history_rag_query_vec == [0.5, 0.5]


async def test_a_no_keeps_the_turns_own_scope(fake_redis) -> None:
    _kept(0.01)
    blocks = await _blocks("what car do i have", slim=True)
    assert not blocks.about_self
    assert "brother" not in blocks.memory_block


@pytest.mark.parametrize("memory_on", [True, False])
async def test_a_new_turn_starts_the_self_read_beside_its_own(memory_on: bool) -> None:
    """The wiring: a turn's line goes to the self read as it loads, with the user's switch."""
    from app.modules.chat.transport import stream_entry

    begin_turn()
    user = SimpleNamespace(
        id=uuid4(),
        memory_enabled=memory_on,
        memory_include_sensitive=False,
        web_search_enabled=True,
        location_enabled=False,
        timezone=None,
    )
    turn = SimpleNamespace(user=user, recent=[])
    line = "what do u know about me"
    with patch.object(stream_entry, "start_self_read") as started:
        stream_entry._turn_settings(Settings(live_read_enabled=False), turn, None, line)  # type: ignore[arg-type]
    assert started.call_args.args[1] == line
    assert started.call_args.kwargs["memory_on"] is memory_on


async def test_past_the_spend_cap_nothing_is_read() -> None:
    """A spend gate (``test_spend_cap_outages``): past the day's cap the Decider is not asked,
    and the word rules' scope stands."""
    from app.modules.chat.decision import self_read

    decide = AsyncMock()
    with (
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=True)),
        patch("app.gateways.decider_gateway.decide", decide),
    ):
        assert await self_read._odds(Settings(), "what do u know about me", []) is None
    decide.assert_not_awaited()
