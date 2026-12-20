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


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["verified_subject", "unverified_subject"])
async def test_a_solvers_verdict_outweighs_the_read_calling_it_everyday(field: str) -> None:
    """#3147 review: a turn the read calls everyday that a subject solver answered or
    declined is still a STEM reply; the solver is asked first."""
    begin_turn_trace("new")
    ctx = _turn("Solve 2x + 5 = 17", _read("everyday"))
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.routed_subject == "everyday"
    setattr(ctx, field, SimpleNamespace() if field == "verified_subject" else "math")
    assert turn_lane.stem_reply(ctx, _SETTINGS) is True


@pytest.mark.asyncio
@pytest.mark.parametrize(("subject", "stem"), [("physics", True), ("everyday", False)])
async def test_a_read_settled_after_prep_still_decides_the_host(
    monkeypatch: pytest.MonkeyPatch, subject: str, stem: bool
) -> None:
    """#3147 review: a turn that did not wait for the read (Auto off, a dispute) has no
    ``routed_subject``; the read settled by the reply's start decides, not prep's timing."""
    ctx = _turn("explain why d/dx sin x = cos x", _read(subject))
    assert ctx.routed_subject is None
    monkeypatch.setattr(turn_lane, "current_turn_reading", lambda: None)
    assert turn_lane.stem_reply(ctx, _SETTINGS) is stem


@pytest.mark.asyncio
async def test_a_spoken_turn_stays_on_the_fastest_hosts() -> None:
    """#3147 review: live talk speaks its first sentence when the reply's text begins; the
    cheap hosts' 2-14 s start would be silence in the call. A spoken turn is never STEM."""
    spoken = isolated_settings(spoken_turn=True)
    ctx = _turn("A hard physics question", _read("physics"))
    ctx.verified_subject = SimpleNamespace()  # type: ignore[assignment]
    assert turn_lane.stem_reply(ctx, spoken) is False


@pytest.mark.asyncio
@pytest.mark.parametrize(("worked", "stem"), [(True, False), (False, True)])
async def test_a_held_worked_reply_goes_to_the_fastest_hosts(worked: bool, stem: bool) -> None:
    """Owner, 2026-12-20: a worked reply is held from the phone until finalize settles it,
    so on the cheap hosts the user watched 8-12 s of typing dots; it takes the fastest.
    The same physics turn with no worked layout streams as it is written, and stays cheap."""
    from app.modules.chat.worked.worked_answers import WorkedLayout

    begin_turn_trace("new")
    ctx = _turn("A ball falls from 45 m. How long does it take?", _read("physics"))
    await decide_from_the_read(ctx, _SETTINGS)
    ctx.unverified_subject = "physics"
    ctx.worked = WorkedLayout() if worked else None
    assert turn_lane.stem_reply(ctx, _SETTINGS) is stem


def test_with_no_read_the_subject_readers_decide(monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = _turn("Solve 2x + 5 = 17", None)
    monkeypatch.setattr(turn_lane, "current_turn_reading", lambda: None)
    assert turn_lane.stem_reply(ctx, _SETTINGS) is False
    claimed = SimpleNamespace(reads=lambda *_a, **_k: True, solve_subject=None, subject="math")
    monkeypatch.setattr(turn_lane, "current_turn_reading", lambda: claimed)
    assert turn_lane.stem_reply(ctx, _SETTINGS) is True


@pytest.mark.parametrize(("routed", "stem"), [("maths", True), ("physics", True), (None, False)])
@pytest.mark.asyncio
async def test_the_reply_call_carries_the_turns_stem_flag(routed: str | None, stem: bool) -> None:
    """The chat's reply call is told whether its turn is STEM (``stream_paths._stream_round``),
    which is what sends it to the cheapest full-precision hosts."""
    from collections.abc import AsyncIterator
    from types import SimpleNamespace
    from uuid import uuid4

    from app.modules.chat.transport.stream_accum import StreamAccum
    from app.modules.chat.transport.stream_paths import run_llm_token_stream
    from app.modules.chat.turn_prep.context import StreamContext
    from app.tests.fakes import isolated_settings, redis_mock
    from app.tests.modules.chat.chat_test_support import turn_deps

    seen: list[bool] = []

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        seen.append(kwargs["stem"])
        kwargs["stream_meta"]["model_alias"] = kwargs["model_alias"]
        yield "ok"

    content = "Hi there, how are you?"
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="smart-chat",
        prompt_messages=[{"role": "user", "content": content}],
        run_title=False,
        user_message_content=content,
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.routed_subject = routed
    llm = SimpleNamespace(stream_chat_completion=stream_chat_completion)
    tokens = [
        token
        async for token in run_llm_token_stream(
            turn_deps(llm=llm),
            redis_mock(exists=0),
            isolated_settings(),
            ctx,
            usage={},
            outcome=None,
            on_reasoning=None,
            accum=StreamAccum(),
            should_cancel=None,
        )
    ]
    assert tokens == ["ok"]
    assert seen == [stem]


@pytest.mark.asyncio
async def test_a_late_read_routes_a_multi_part_message_as_auto_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#3147 review: on a turn that did not wait for the read, a message the read calls
    everyday whose one request is a maths problem the readers claimed went to the fastest
    hosts, while Auto (``routed_by``) sent the same message to the STEM hosts."""
    ctx = _turn("A ball from a 45 m cliff … Also solve x³−6x²+11x−6=0", _read("everyday"))
    claimed = SimpleNamespace(reads=lambda *_a, **_k: True, solve_subject="math", subject=None)
    monkeypatch.setattr(turn_lane, "current_turn_reading", lambda: claimed)
    assert ctx.routed_subject is None
    assert turn_lane.stem_reply(ctx, _SETTINGS) is True


@pytest.mark.asyncio
async def test_a_late_read_with_no_effort_leaves_the_host_to_the_readers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A read that answered no effort settled nothing: the subject readers decide, as with
    no read at all."""
    read = TurnDecision.model_validate({"live": False, "subject": "physics", "work": None})
    assert read.effort is None
    ctx = _turn("What is 2 + 2?", read)
    monkeypatch.setattr(turn_lane, "current_turn_reading", lambda: None)
    assert turn_lane.stem_reply(ctx, _SETTINGS) is False


@pytest.mark.asyncio
async def test_the_reply_call_gets_the_rest_gate_built_on_the_turns_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review of #3147: the gate tests built the gate by hand, so a reply call that dropped
    ``stem_hosts_open``, or a gate built without the turn's probe, failed nothing: the
    3-minute rest would never apply and a claimed probe would go back to the cheap hosts. The
    gate also gets the turn's open and half-open models, and the call its rest."""
    from collections.abc import AsyncIterator
    from uuid import uuid4

    from app.modules.chat.transport import stream_paths
    from app.modules.chat.transport.stream_accum import StreamAccum
    from app.modules.chat.turn_prep.context import StreamContext
    from app.tests.fakes import isolated_settings, redis_mock
    from app.tests.modules.chat.chat_test_support import turn_deps

    async def rest(_alias: str) -> None:
        return None

    probe, gate = object(), SimpleNamespace(rest=rest)
    built: list[tuple[object, object]] = []
    monkeypatch.setattr(stream_paths, "probe_gate", lambda *_a: probe)

    def stem_hosts_gate(_redis: object, _health: object, may_try: object, recovering: object):
        built.append((may_try, recovering))
        return gate

    monkeypatch.setattr(stream_paths, "stem_hosts_gate", stem_hosts_gate)
    passed: list[tuple[object, object, object]] = []

    async def stream_chat_completion(**kwargs: Any) -> AsyncIterator[str]:
        passed.append((kwargs["may_try"], kwargs["stem_hosts_open"], kwargs["stem_hosts_rest"]))
        kwargs["stream_meta"]["model_alias"] = kwargs["model_alias"]
        yield "ok"

    content = "Solve 2x + 5 = 17"
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="smart-chat",
        prompt_messages=[{"role": "user", "content": content}],
        run_title=False,
        user_message_content=content,
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.half_open_models = frozenset({"smart-chat"})
    ctx.cooling_models = frozenset({"hy4-flash"})
    llm = SimpleNamespace(stream_chat_completion=stream_chat_completion)
    tokens = [
        token
        async for token in stream_paths.run_llm_token_stream(
            turn_deps(llm=llm),
            redis_mock(exists=0),
            isolated_settings(),
            ctx,
            usage={},
            outcome=None,
            on_reasoning=None,
            accum=StreamAccum(),
            should_cancel=None,
        )
    ]
    assert tokens == ["ok"]
    # The gate closes the cheap hosts of every model whose breaker is not closed.
    assert built == [(probe, frozenset({"smart-chat", "hy4-flash"}))]
    assert passed == [(probe, gate, rest)]
