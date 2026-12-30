"""A spoken turn's lane (``spoken_turn``): Auto's everyday lane with thinking off, and
a maths, physics or chemistry question the lane and thinking a typed turn would get (owner,
2026-12-17: "use fast model"; a spoken reply waits mostly on the turn's first token)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.models.orm import User
from app.models.routing_lanes import ROUTING
from app.modules.chat.decision import turn_lane
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.model_routing.decided import fast_effort
from app.modules.chat.transport.spoken_turn import spoken_settings
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.tests.fakes import isolated_settings

_TYPED = isolated_settings()
_SPOKEN = spoken_settings(_TYPED)


def _read(subject: str, think: bool, hard: bool) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": subject, "think": think, "hard": hard, "work": None}
    )


def _turn(content: str, read: TurnDecision | None, *, thinking: str = "off") -> StreamContext:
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
    ctx.auto_routed, ctx.thinking = True, thinking
    ctx.fallback_models = ["smart-chat", "everyday-chat"]
    future: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
    future.set_result(read)
    ctx.live_read = future  # type: ignore[assignment]
    return ctx


@pytest.mark.parametrize(
    ("subject", "effort", "fast", "expected"),
    [
        ("everyday", "high", True, "none"),
        ("code", "low", True, "none"),
        ("money", "high", True, "none"),
        (None, "high", True, "none"),
        ("maths", "high", True, "high"),
        ("physics", "low", True, "low"),
        ("chemistry", "high", True, "high"),
        ("everyday", "high", False, "high"),
    ],
)
def test_fast_effort_keeps_only_stem_efforts(
    subject: str | None, effort: Any, fast: bool, expected: str
) -> None:
    assert fast_effort(subject, effort, fast=fast) == expected


def test_spoken_settings_turn_the_fast_lane_on_and_typed_turns_keep_it_off() -> None:
    assert _TYPED.spoken_turn is False
    assert _SPOKEN.spoken_turn is True


@pytest.mark.parametrize(
    "switch",
    [
        # A picture in place of the reply: the call went silent while it was made.
        "image_generation_enabled",
        "image_search_enabled",
        # A rewrite at finalize, after the words were said: the saved reply would differ.
        "formal_reader_enabled",
        "math_formal_reader_enabled",
        "claim_check_enabled",
        "quiz_check_enabled",
    ],
)
def test_spoken_settings_leave_out_what_the_voice_cannot_say(switch: str) -> None:
    assert getattr(_TYPED, switch) is True
    assert getattr(_SPOKEN, switch) is False


@pytest.mark.asyncio
async def test_fast_turn_a_hard_everyday_question_stays_on_the_everyday_lane_unthinking() -> None:
    begin_turn_trace("new")
    question = "Should we hire two juniors or one senior?"
    typed = _turn(question, _read("everyday", True, True))
    await decide_from_the_read(typed, _TYPED)
    assert (typed.model, typed.thinking) == (ROUTING.hard, "deep")
    spoken = _turn(question, _read("everyday", True, True))
    await decide_from_the_read(spoken, _SPOKEN)
    calm = _turn(question, _read("everyday", False, False))
    await decide_from_the_read(calm, _TYPED)
    # The lane an everyday question with no effort gets typed, and no thinking.
    assert (spoken.model, spoken.thinking) == (calm.model, "off")
    assert calm.thinking == "light"


@pytest.mark.asyncio
async def test_fast_turn_a_stem_question_keeps_the_typed_lane_and_thinking() -> None:
    question = "A 2 kg block slides down a 30 degree incline with friction 0.2; find a."
    typed = _turn(question, _read("physics", True, True))
    await decide_from_the_read(typed, _TYPED)
    spoken = _turn(question, _read("physics", True, True))
    await decide_from_the_read(spoken, _SPOKEN)
    assert (spoken.model, spoken.thinking) == (typed.model, typed.thinking)
    assert spoken.model == ROUTING.math


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("subject", "spoken_level"),
    [("everyday", "off"), ("maths", "light"), ("physics", "light"), ("chemistry", "light")],
)
async def test_a_spoken_turn_thinks_a_little_only_on_school_science(
    subject: str, spoken_level: str
) -> None:
    question = "A 2 kg block slides at 3 m/s; find its kinetic energy."
    typed = _turn(question, _read(subject, False, False))
    await decide_from_the_read(typed, _TYPED)
    spoken = _turn(question, _read(subject, False, False))
    await decide_from_the_read(spoken, _SPOKEN)
    assert (typed.thinking, spoken.thinking) == ("light", spoken_level)
    assert spoken.model == typed.model


@pytest.mark.asyncio
async def test_fast_turn_with_no_read_goes_unthinking_unless_the_readers_claim_stem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    question = "Tell me about the history of Rome"
    typed = _turn(question, None, thinking="deep")
    await decide_from_the_read(typed, _TYPED)
    assert typed.thinking == "deep"
    spoken = _turn(question, None, thinking="deep")
    await decide_from_the_read(spoken, _SPOKEN)
    assert spoken.thinking == "off"
    # On the lane an everyday question with no effort gets, not the rules' model.
    calm = _turn(question, _read("everyday", False, False))
    await decide_from_the_read(calm, _TYPED)
    assert spoken.model == calm.model
    # A one-request message: its own subject, no several-request solve (``reading.py``).
    claimed = SimpleNamespace(reads=lambda *_a, **_k: True, solve_subject=None, subject="math")
    monkeypatch.setattr(turn_lane, "current_turn_reading", lambda: claimed)
    stem = _turn("solve 2x + 5 = 17", None, thinking="hard")
    await decide_from_the_read(stem, _SPOKEN)
    assert (stem.model, stem.thinking) == ("free-chat", "hard")
    # With none it gets easy sums wrong (``decided.fast_level``).
    light = _turn("what's 12 times 8", None, thinking="light")
    await decide_from_the_read(light, _SPOKEN)
    assert light.thinking == "light"


@pytest.mark.asyncio
async def test_fast_turn_never_undoes_an_escalation() -> None:
    spoken = _turn("Why is the sky blue?", None, thinking="escalate")
    await decide_from_the_read(spoken, _SPOKEN)
    assert spoken.thinking == "escalate"
