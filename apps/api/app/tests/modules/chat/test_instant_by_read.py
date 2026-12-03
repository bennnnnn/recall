"""An instant reply the read says the message did not ask for gives way to the model (QA,
2026-11-22)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.modules.chat.decision.instant_by_read import instant_reply_by_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.prompt_constants.format import READER_NOTE
from app.modules.web_search import LOCATION_ASK_OPENING
from app.services.solving import VerifiedSolveBlock

_SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
_ASK = f"{LOCATION_ASK_OPENING}, so I can't answer that for where you are."


def _read(**fields: Any) -> asyncio.Task[TurnDecision | None]:
    decision = TurnDecision.model_validate(
        {"live": False, "subject": "everyday", "think": False, **fields}
    )

    async def answer() -> TurnDecision | None:
        return decision

    return asyncio.ensure_future(answer())


def _ctx(
    reply: str | None,
    read: asyncio.Future[TurnDecision | None] | None,
    verified: object = None,
    **fields: Any,
) -> Any:
    turn = {
        "followup_problem": None,
        "prior_count": 0,
        "prompt_messages": [],
        "recent_messages": [],
        "user_message_content": "",
        "solve_set_aside": False,
        **fields,
    }
    return SimpleNamespace(instant_reply=reply, live_read=read, verified_subject=verified, **turn)


@pytest.mark.asyncio
async def test_a_location_ask_goes_when_the_read_needs_no_live_facts() -> None:
    """ "you think it means I am sad?" after a dream got the canned location ask."""
    ctx = _ctx(_ASK, _read(follow="answer"))
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply is None


@pytest.mark.asyncio
async def test_a_location_ask_stays_for_a_nearby_search() -> None:
    ctx = _ctx(_ASK, _read(live=True, query="pharmacy near me"))
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply == _ASK


@pytest.mark.parametrize("follow", ["explain", "more"])
@pytest.mark.asyncio
async def test_a_verified_instant_reply_goes_when_it_is_asked_explained(follow: str) -> None:
    ctx = _ctx(
        "**Given** ... ```answer\nC = 62.80 cm\n```", _read(follow=follow), verified=object()
    )
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply is None


@pytest.mark.asyncio
async def test_without_a_read_the_instant_reply_stands() -> None:
    ctx = _ctx(_ASK, None)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply == _ASK
    solved = _ctx("**Given** ...", _read(follow="none"), verified=object())
    await instant_reply_by_read(solved, _SETTINGS)
    assert solved.instant_reply == "**Given** ..."


# The block a physics solve of "wouldnt V_th just be 10 V?" told the reply (500-turn chat
# test, 2026-12-03, aisha#32), and the turn's prompt around it.
_BLOCK = VerifiedSolveBlock(text="Verified physics result: I = V / R = 3.33 A", subject="physics")
_PROMPT = [
    {"role": "system", "content": "Rules."},
    {"role": "system", "content": f"{_BLOCK.text}\n\nPolicy."},
    {"role": "user", "content": "wouldnt V_th just be 10 V?"},
]


@pytest.mark.parametrize("follow", ["explain", "more"])
@pytest.mark.asyncio
async def test_a_solve_of_a_line_about_the_last_reply_goes(follow: str) -> None:
    """A line about the last reply is no new problem: its solve goes, card, pictures and the
    result told to the reply. Its subject's policy stays, the scan-layout note the solve took
    away comes back, and the tool loop does not solve the line again (review of #2746)."""
    ctx = _ctx(None, _read(follow=follow), _BLOCK, prior_count=6, prompt_messages=list(_PROMPT))
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.verified_subject is None and ctx.solve_set_aside is True
    contents = [m["content"] for m in ctx.prompt_messages]
    assert contents == ["Rules.", "Policy.", READER_NOTE, _PROMPT[2]["content"]]


@pytest.mark.asyncio
async def test_a_lesson_s_line_gets_no_scan_layout_note_back() -> None:
    """A lesson lays out its own sections: the note was never there to give back."""
    lesson = [
        SimpleNamespace(role="assistant", content="### Lesson 1: Thevenin\n\nWhich is it, a or b?"),
        SimpleNamespace(role="user", content="wouldnt V_th just be 10 V?"),
    ]
    ctx = _ctx(
        None,
        _read(follow="explain"),
        _BLOCK,
        prior_count=6,
        prompt_messages=list(_PROMPT),
        recent_messages=lesson,
        user_message_content="wouldnt V_th just be 10 V?",
    )
    await instant_reply_by_read(ctx, _SETTINGS)
    assert READER_NOTE not in [m["content"] for m in ctx.prompt_messages]


def test_a_solve_set_aside_is_not_offered_to_the_tool_loop() -> None:
    from app.modules.chat.transport.stream_paths import _LoopGate

    turn = SimpleNamespace(
        user_message_content="wait, why does 2x + 5 = 17 give x = 6?",
        lightweight_turn=False,
        instant_reply=None,
        verified_subject=None,
        search_sources=[],
        solve_timed_out=False,
        photo_missed=False,
        picture_declined=False,
        solve_set_aside=True,
    )
    assert "sympy" in _LoopGate.of(turn).skip_tools  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("follow", "fields"),
    [
        # A new problem, a change to the last one, an answer: the solve answers the line.
        ("none", {"prior_count": 6}),
        ("change", {"prior_count": 6}),
        ("answer", {"prior_count": 6}),
        # "why?" after a projectile: the subjects solved the problem it points back to.
        ("explain", {"prior_count": 6, "followup_problem": "A ball is thrown up at 20 m/s."}),
    ],
)
@pytest.mark.asyncio
async def test_a_solve_the_line_asks_for_stays(follow: str, fields: dict[str, Any]) -> None:
    ctx = _ctx(None, _read(follow=follow), _BLOCK, prompt_messages=list(_PROMPT), **fields)
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.verified_subject is _BLOCK
    assert ctx.prompt_messages == _PROMPT


@pytest.mark.asyncio
async def test_without_a_read_in_time_the_solve_stands() -> None:
    late: asyncio.Future[TurnDecision | None] = asyncio.get_running_loop().create_future()
    settings = Settings(_env_file=None, live_read_wait_seconds=0.01)  # type: ignore[call-arg]
    ctx = _ctx(None, late, _BLOCK, prior_count=6, prompt_messages=list(_PROMPT))
    await instant_reply_by_read(ctx, settings)
    assert ctx.verified_subject is _BLOCK
