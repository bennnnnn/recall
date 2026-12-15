"""An everyday "Try again" runs quick, a hard or STEM one thinks (``decision.regenerate_pace``).

MODEL-02 (owner, 2026-11-13) moved every regenerate on Auto to the plan's thinking model at its
escalate level; a history question's regenerate then waited 24.8 s for its first word on DeepSeek
at high (QA chat, 2026-12-13). The owner narrowed it (2026-12-14): an everyday regenerate runs on
Claude Haiku 5.5 with thinking off, and only a hard or a maths, physics or chemistry one escalates.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models import model_catalog
from app.models.orm import User
from app.models.routing_lanes import ROUTING
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.model_routing import choice as model_choice
from app.modules.chat.model_routing.thinking import thinks_on_escalate
from app.modules.chat.turn_prep.context import RegenerateBackup, StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.modules.chat.worked.worked_render import WorkedLayout
from app.services.solving import VerifiedSolveBlock
from app.tests.fakes import isolated_settings, make_user

_SETTINGS = isolated_settings()
_QUICK = ROUTING.regenerate_everyday
_EVERYDAY = model_catalog.auto_fast_alias()
# The model each plan's regenerate escalates to from the everyday model (MODEL-02).
_ESCALATED = {"free": ROUTING.math_backups[ROUTING.math_free], "pro": ROUTING.math}


def _user(plan: str, enabled_models: list[str] | None = None) -> Any:
    return make_user(plan=plan, enabled_models=enabled_models)


# --- which quick model a regenerate may take (``choice.resolve_regenerate_quick``) ---------


@pytest.mark.parametrize("plan", ["free", "pro"])
def test_an_auto_regenerate_may_run_quick_on_claude_haiku(plan: str) -> None:
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    assert model_choice.resolve_regenerate_quick(_user(plan), None, _EVERYDAY, settings) == _QUICK
    assert model_choice.resolve_regenerate_quick(_user(plan), "auto", _EVERYDAY, settings) == _QUICK
    # The quick model sends no reasoning when its thinking is off.
    assert model_catalog.get(_QUICK).thinking_off == "none"


@pytest.mark.parametrize("plan", ["free", "pro"])
def test_claude_haiku_switched_off_keeps_the_escalation(plan: str) -> None:
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    pool = ["auto", _EVERYDAY, ROUTING.math if plan == "pro" else ROUTING.math_free]
    assert (
        model_choice.resolve_regenerate_quick(_user(plan, pool), None, _EVERYDAY, settings) is None
    )


@pytest.mark.parametrize("plan", ["free", "pro"])
def test_claude_haiku_failing_keeps_the_escalation(plan: str) -> None:
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    cooling = frozenset({_QUICK})
    quick = model_choice.resolve_regenerate_quick(
        _user(plan), None, _EVERYDAY, settings, unhealthy=cooling
    )
    assert quick is None


@pytest.mark.parametrize("plan", ["free", "pro"])
def test_a_reply_the_quick_model_wrote_is_never_redone_by_the_same_call(plan: str) -> None:
    """The everyday model failed and its backup, Claude Haiku 5.5 with thinking off, wrote the
    reply: quick, "Try again" would repeat that very call (review of #3063). It escalates, and
    the escalation thinks on that model."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    user = _user(plan)
    assert model_choice.resolve_regenerate_quick(user, None, _QUICK, settings) is None
    escalated = model_choice.resolve_regenerate_model(user, None, "hi", _QUICK, settings)
    assert escalated == _QUICK and thinks_on_escalate(escalated)


def test_a_model_the_user_picked_or_auto_off_keeps_its_regenerate() -> None:
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    picked = model_choice.resolve_regenerate_quick(_user("pro"), ROUTING.math, _EVERYDAY, settings)
    assert picked is None
    manual = _user("pro", [_EVERYDAY, _QUICK])  # Auto switched off
    assert model_choice.resolve_regenerate_quick(manual, None, _EVERYDAY, settings) is None


# --- the read picks the pace (``decide_from_the_read``) ------------------------------------


def _read(subject: str, effort: str) -> TurnDecision:
    think = effort != "none"
    return TurnDecision.model_validate(
        {"live": False, "subject": subject, "think": think, "hard": effort == "high"}
    )


def _done(read: TurnDecision | None) -> asyncio.Future[Any]:
    future: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
    future.set_result(read)
    return future


def _regenerate(plan: str, read: Any, *, quick: str | None = _QUICK) -> StreamContext:
    """A regenerate as it loads: the plan's escalation, thinking a level more, and the quick
    model it may take instead."""
    content = "Who was the first emperor of Rome and how did he come to power?"
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model=_ESCALATED[plan],
        prompt_messages=[{"role": "user", "content": content}],
        run_title=False,
        user_message_content=content,
        reserved_tokens=100,
        max_output_tokens=100,
        thinking="escalate",
        regenerate_backup=RegenerateBackup(
            content="Augustus.", model=_EVERYDAY, message_id=uuid4()
        ),
        regenerate_quick=quick,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan=plan)
    ctx.fallback_models = [_EVERYDAY]
    ctx.recent_messages = [
        SimpleNamespace(role="user", content=content),
        SimpleNamespace(role="assistant", content="Augustus."),
    ]
    ctx.live_read = read
    return ctx


@pytest.mark.parametrize("plan", ["free", "pro"])
@pytest.mark.parametrize(
    ("subject", "effort"), [("everyday", "none"), ("everyday", "low"), ("code", "low")]
)
@pytest.mark.asyncio
async def test_an_everyday_regenerate_runs_quick_with_thinking_off(
    plan: str, subject: str, effort: str
) -> None:
    trace = begin_turn_trace("regenerate")
    ctx = _regenerate(plan, _done(_read(subject, effort)))
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (_QUICK, "off")
    assert trace.route == "regenerate_quick"
    # Failing, it falls back to the escalation's model first, then the turn's backups.
    if _ESCALATED[plan] != _QUICK:
        assert ctx.fallback_models[0] == _ESCALATED[plan]
    assert _QUICK not in ctx.fallback_models and _EVERYDAY in ctx.fallback_models


@pytest.mark.parametrize("plan", ["free", "pro"])
@pytest.mark.parametrize(
    ("subject", "effort"),
    [
        ("everyday", "high"),
        ("code", "high"),
        ("maths", "none"),
        ("physics", "low"),
        ("chemistry", "high"),
    ],
)
@pytest.mark.asyncio
async def test_a_hard_or_stem_regenerate_keeps_its_escalation(
    plan: str, subject: str, effort: str
) -> None:
    ctx = _regenerate(plan, _done(_read(subject, effort)))
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (_ESCALATED[plan], "escalate")
    assert ctx.fallback_models == [_EVERYDAY]


@pytest.mark.parametrize("plan", ["free", "pro"])
@pytest.mark.asyncio
async def test_with_claude_haiku_off_or_failing_an_everyday_regenerate_escalates(plan: str) -> None:
    """No quick model (switched off, cooling, a model the user picked): today's escalation."""
    ctx = _regenerate(plan, _done(_read("everyday", "none")), quick=None)
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (_ESCALATED[plan], "escalate")


@pytest.mark.asyncio
async def test_with_no_read_a_line_the_readers_leave_runs_quick() -> None:
    """The read gave no answer in time: the subject readers claimed nothing, so quick."""
    ctx = _regenerate("pro", _done(None))
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (_QUICK, "off")


_VERIFIED = VerifiedSolveBlock(text="15% of 240 = 36", subject="math")


@pytest.mark.parametrize(
    "claim",
    [
        {"verified_subject": _VERIFIED},
        {"worked": WorkedLayout()},
        {"unverified_subject": "physics"},
        {"solver_unverified": True},
        # "Monthly payment on a $300,000 mortgage at 6.5% over 30 years?": the money card
        # worked it, and no subject reader claims it (review 2 of #3063).
        {"money": SimpleNamespace(request=None)},
    ],
    ids=["verified", "worked", "unverified", "solver_unverified", "money"],
)
@pytest.mark.parametrize(
    "read", [None, ("everyday", "none"), ("money", "low")], ids=["no read", "everyday", "money"]
)
@pytest.mark.asyncio
async def test_a_line_the_readers_claim_keeps_its_escalation_read_or_not(
    claim: dict[str, Any], read: tuple[str, str] | None
) -> None:
    """ "What's 15% of $240?": the readers worked it, the read may call it everyday or money.
    With the read in time it ran quick and with the read late it escalated (review of #3063):
    a line a server path worked keeps its lane and level either way."""
    ctx = _regenerate("pro", _done(None if read is None else _read(*read)))
    for name, value in claim.items():
        setattr(ctx, name, value)
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (ROUTING.math, "escalate")


@pytest.mark.asyncio
async def test_a_regenerate_waits_for_the_read_to_pick_its_pace() -> None:
    """Not yet in when the reply asks: the turn waits for it (``pace_at_stake``), as a lane move
    does, rather than taking the no-read path at once."""
    loop = asyncio.get_running_loop()
    pending: asyncio.Future[Any] = loop.create_future()
    loop.call_later(0.05, pending.set_result, _read("maths", "low"))
    ctx = _regenerate("pro", pending)
    await decide_from_the_read(ctx, _SETTINGS)
    assert (ctx.model, ctx.thinking) == (ROUTING.math, "escalate")


@pytest.mark.parametrize(
    "claim",
    [{"verified_subject": _VERIFIED}, {"money": SimpleNamespace(request=None)}],
    ids=["verified", "money"],
)
@pytest.mark.asyncio
async def test_a_claimed_regenerate_does_not_wait_for_the_read(claim: dict[str, Any]) -> None:
    """ "Solve 2x+3=7" verified: the escalation stands whatever the read says, so the turn does
    not wait the read's 1.2 s for it (review 2 of #3063)."""
    pending: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    ctx = _regenerate("pro", pending)
    for name, value in claim.items():
        setattr(ctx, name, value)
    await asyncio.wait_for(decide_from_the_read(ctx, _SETTINGS), timeout=0.5)
    assert not pending.done()
    assert (ctx.model, ctx.thinking) == (ROUTING.math, "escalate")
    pending.cancel()
