"""Which replies go to a model's cheapest full-precision host (``turn_lane.stem_reply``):
maths, physics and chemistry; chat keeps the fastest (owner, 2026-12-19: "stem slow and
chat fast")."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.models.orm import User
from app.modules.chat.decision import turn_lane
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.tests.fakes import isolated_settings

_SETTINGS = isolated_settings()


def _read(subject: str) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": subject, "think": True, "hard": True, "work": None}
    )


def _turn(content: str, read: TurnDecision | None) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": content}],
        run_title=False,
        user_message_content=content,
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan="pro")
    ctx.auto_routed, ctx.thinking = True, "off"
    ctx.fallback_models = ["smart-chat", "qwen-4"]
    if read is not None:  # a read only where a loop runs (``decide_from_the_read``)
        future: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
        future.set_result(read)
        ctx.live_read = future  # type: ignore[assignment]
    return ctx


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("subject", "stem"),
    [("maths", True), ("physics", True), ("chemistry", True), ("everyday", False)],
)
async def test_the_reads_subject_decides_the_host(subject: str, stem: bool) -> None:
    begin_turn_trace("new")
    ctx = _turn("A question", _read(subject))
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.routed_subject == subject
    assert turn_lane.stem_reply(ctx, _SETTINGS) is stem


@pytest.mark.parametrize("field", ["verified_subject", "unverified_subject"])
def test_a_turn_a_subject_solver_answered_or_declined_is_stem(field: str) -> None:
    ctx = _turn("Solve 2x + 5 = 17", None)
    setattr(ctx, field, SimpleNamespace() if field == "verified_subject" else "math")
    assert turn_lane.stem_reply(ctx, _SETTINGS) is True


def test_with_no_read_the_subject_readers_decide(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _turn("Solve 2x + 5 = 17", None)
    monkeypatch.setattr(turn_lane, "current_turn_reading", lambda: None)
    assert turn_lane.stem_reply(ctx, _SETTINGS) is False
    claimed = SimpleNamespace(reads=lambda *_a, **_k: True, solve_subject=None, subject="math")
    monkeypatch.setattr(turn_lane, "current_turn_reading", lambda: claimed)
    assert turn_lane.stem_reply(ctx, _SETTINGS) is True
