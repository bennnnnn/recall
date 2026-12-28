"""A line answered again is read for live facts, as a new one is (``chat.decision.turn_decision``).

Regenerating a textbook physics problem (four runners, 100 m, their speeds) searched the
web (2026-11-09): a regenerate started no read, so the reply's own model decided alone,
and GPT-6 Luna, its thinking raised for a second try, searched. The read now runs on the
line answered again, with the chat before it, and the reply is told what it found.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.orm import Chat, User
from app.modules.chat import turn_load
from app.modules.chat.client_message import claim_key
from app.modules.chat.decision import turn_decision
from app.modules.chat.prompt.prompt_builder import PromptStats
from app.modules.chat.transport import stream_entry
from app.modules.chat.turn_load import RegenerateTurn
from app.modules.chat.turn_prep.context import TurnPromptBundle
from app.modules.chat.turn_prep.request import ClientGeoContext
from app.modules.conversation.service import current_turn_identity
from app.services import model_health
from app.services.model_health import Breakers
from app.tests.fakes import redis_mock
from app.tests.modules.chat.chat_test_support import FakeSessionCM, turn_deps

_PROBLEM = "Four runners ran 100 m in 12, 13, 14 and 15 s. Find each runner's speed."


def _row(role: str, content: str) -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), role=role, content=content, model="everyday-chat")


def _turn(recent: list[Any]) -> RegenerateTurn:
    return RegenerateTurn(
        user=MagicMock(),
        chat=MagicMock(),
        model="everyday-chat",
        content=_PROBLEM,
        prior_count=len(recent),
        turn_mode=MagicMock(),
        backup=None,
        omit_message_ids=None,
        recent=recent,
    )


@pytest.mark.parametrize("redone", [True, False])
def test_the_read_sees_the_chat_before_the_line_answered_again(redone: bool) -> None:
    earlier = [_row("user", "hi"), _row("assistant", "Hello!")]
    line = [_row("user", _PROBLEM)]
    reply = [_row("assistant", "Speeds: 8.33, 7.69, 7.14 and 6.67 m/s.")] if redone else []
    assert _turn(earlier + line + reply).before_line == earlier


async def _regenerate(
    window: list[Any],
    health: Breakers | None = None,
    *,
    redis: Any = None,
    ids: tuple[Any, Any] | None = None,
    on_stream: Any = None,
) -> dict[str, Any]:
    """Answer the window's line again, with every step but the read faked; what the turn
    built: its tokens, its request, its context and the read's start."""
    owner, chat_id = ids or (uuid4(), uuid4())
    read = MagicMock(name="read")
    captured: dict[str, Any] = {"read": read, "start": MagicMock(return_value=read)}
    resource = SimpleNamespace(
        reserve=AsyncMock(),
        reserved_tokens=100,
        search_budget=lambda *_: None,
        turn_left=AsyncMock(return_value=True),
    )

    @asynccontextmanager
    async def resources(*_args: Any, **_kwargs: Any) -> Any:
        yield resource

    async def build(request: Any, *_args: Any) -> TurnPromptBundle:
        captured["request"] = request
        return TurnPromptBundle(
            prompt_messages=[{"role": "user", "content": _PROBLEM}],
            stats=PromptStats(),
            instant_reply=None,
            max_out=100,
            fallback_models=[],
            lightweight=False,
            rich_context=False,
            geo=ClientGeoContext(
                user_location=None,
                client_lat=None,
                client_lng=None,
                has_geo_fix=False,
                geo_query=False,
                ambiguous_nearby=False,
            ),
            local_tz="UTC",
            half_open_models=request.half_open_models,
        )

    async def final_stream(_deps: Any, _redis: Any, _settings: Any, ctx: Any, **_kw: Any) -> Any:
        if on_stream is not None:
            await on_stream()
        captured["ctx"] = ctx
        yield "Speeds …"

    deps = turn_deps(
        session_factory=FakeSessionCM,
        users={"get_by_id": AsyncMock(return_value=User(id=owner, email="a@b.c", name="A"))},
        chats={"get_by_id": AsyncMock(return_value=Chat(id=chat_id, user_id=owner))},
        messages={
            "list_recent": AsyncMock(return_value=window),
            "count_for_chat": AsyncMock(return_value=len(window)),
        },
        model_choice={"resolve_regenerate_model": lambda *_args, **_kwargs: "smart-chat"},
        quota={"daily_limit_for_user": lambda *_args: 10000},
    )
    entry = "app.modules.chat.transport.stream_entry"
    intercepts = "app.modules.chat.turn_intercepts"
    with (
        patch(f"{entry}.turn_resources", resources),
        patch.object(turn_load, "wait_for_pending_finalize", AsyncMock()),
        patch(f"{intercepts}.try_image_lookup_for_turn", AsyncMock(return_value=False)),
        patch(f"{intercepts}.try_image_gen_for_turn", AsyncMock(return_value=False)),
        patch(f"{entry}.build_stream_prompt_context", build),
        patch(f"{entry}.top_up_reserve_for_prompt", AsyncMock()),
        patch(f"{entry}.stream_and_finalize", final_stream),
        patch.object(turn_decision, "start_turn_decision", captured["start"]),
        patch.object(model_health, "read_breakers", AsyncMock(return_value=health or Breakers())),
    ):
        captured["tokens"] = [
            token
            async for token in stream_entry.stream_regenerate_response(
                deps, redis or redis_mock(), Settings(), user_id=owner, chat_id=chat_id
            )
        ]
    return captured


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [False, True])
async def test_a_regenerate_starts_the_read_and_hands_it_to_the_turn(fake_redis, missing) -> None:
    owner, chat_id = uuid4(), uuid4()
    earlier = [_row("user", "hi"), _row("assistant", "Hello!")]
    window = [*earlier, _row("user", _PROBLEM), _row("assistant", "Speeds: 8.33 m/s …")]
    identity = (owner, chat_id, uuid4())
    key = claim_key(*identity)
    if missing:
        window.pop()
        window[-1].client_message_id = identity[-1]
        await fake_redis.mset({key: "failed", f"{key}:ended": "failed"})

    async def on_stream() -> None:
        if missing:
            assert current_turn_identity() == identity
            assert await fake_redis.get(key) not in (None, "failed")

    turn = await _regenerate(window, redis=fake_redis, ids=(owner, chat_id), on_stream=on_stream)
    assert current_turn_identity() is None
    assert turn["tokens"] == ["Speeds …"]
    assert turn["start"].call_args.args[1] == _PROBLEM
    assert turn["start"].call_args.kwargs["recent"] == earlier
    assert turn["ctx"].live_read is turn["read"]
    # Its indexing job reads the line answered again, not the chat's latest line.
    assert turn["ctx"].user_message_id == window[2].id


@pytest.mark.asyncio
async def test_a_regenerate_carries_the_model_health_its_load_read() -> None:
    """#3147 review: a Try again while DeepSeek was half-open sent its STEM reply to the
    cheapest hosts, which leave no sample, so the breaker stayed half-open: the regenerate's
    load read the half-open models but never handed them on, and its context never named
    the cooling ones. The reply's gate gets both, as a new turn's does."""
    window = [_row("user", _PROBLEM), _row("assistant", "Speeds: 8.33 m/s …")]
    health = Breakers(cooling=frozenset({"everyday-chat"}), half_open=frozenset({"smart-chat"}))
    turn = await _regenerate(window, health)
    assert turn["request"].half_open_models == {"smart-chat"}
    assert turn["ctx"].half_open_models == {"smart-chat"}
    assert turn["ctx"].cooling_models == {"everyday-chat"}


@pytest.mark.asyncio
async def test_a_regenerate_an_intercept_answers_stops_the_read() -> None:
    """MODEL-06: a picture or photo intercept answers with no reply call, so the read stops
    once the intercept has used it, not billed on to its own timeout."""
    import asyncio

    owner, chat_id = uuid4(), uuid4()
    window = [_row("user", "show me a red panda"), _row("assistant", "[photo]")]
    read = asyncio.ensure_future(asyncio.sleep(30))
    resource = SimpleNamespace(
        reserve=AsyncMock(),
        reserved_tokens=100,
        search_budget=lambda *_: None,
        turn_left=AsyncMock(return_value=True),
    )

    @asynccontextmanager
    async def resources(*_args: Any, **_kwargs: Any) -> Any:
        yield resource

    deps = turn_deps(
        session_factory=FakeSessionCM,
        users={"get_by_id": AsyncMock(return_value=User(id=owner, email="a@b.c", name="A"))},
        chats={"get_by_id": AsyncMock(return_value=Chat(id=chat_id, user_id=owner))},
        messages={
            "list_recent": AsyncMock(return_value=window),
            "count_for_chat": AsyncMock(return_value=len(window)),
        },
        model_choice={"resolve_regenerate_model": lambda *_args, **_kwargs: "everyday-chat"},
    )
    entry = "app.modules.chat.transport.stream_entry"
    intercepts = "app.modules.chat.turn_intercepts"
    with (
        patch(f"{entry}.turn_resources", resources),
        patch.object(turn_load, "wait_for_pending_finalize", AsyncMock()),
        patch(f"{intercepts}._answer_by_read", AsyncMock(return_value=True)),
        patch.object(turn_decision, "start_turn_decision", MagicMock(return_value=read)),
    ):
        tokens = [
            token
            async for token in stream_entry.stream_regenerate_response(
                deps, redis_mock(), Settings(), user_id=owner, chat_id=chat_id
            )
        ]
    assert tokens == []
    await asyncio.sleep(0)
    assert read.cancelled()
