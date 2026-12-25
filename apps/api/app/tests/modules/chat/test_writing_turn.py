"""A piece of writing goes whole in one copy card when the turn's read says the message asks
for one (``chat.writing_turn``), whatever its words or language."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import uuid4

import pytest

from app.modules.chat.decision import decided_turn
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.decider_read import WRITES_AT, decision_fields
from app.modules.chat.decision.layout_questions import LAYOUT_QUESTIONS
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.loose_drafts import plain_copy_cards, settle_loose_draft
from app.modules.chat.prompt_constants.format import NAME_LINK_NOTE, STEPS_FORMAT_HINT
from app.modules.chat.prompt_constants.writing import WRITING_CARD_NOTE
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.modules.chat.writing_turn import put_the_piece_in_a_card
from app.tests.fakes import isolated_settings

_SETTINGS = isolated_settings()


def _read(**fields: Any) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": "everyday", "think": False, **fields}
    )


def _turn(asked: str, read: TurnDecision | None, **fields: Any) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[
            {"role": "system", "content": "rules"},
            {"role": "user", "content": asked},
        ],
        run_title=False,
        user_message_content=asked,
        reserved_tokens=100,
        max_output_tokens=100,
    )
    future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    future.set_result(read)
    ctx.live_read = future  # type: ignore[assignment]
    ctx.steps_open = True
    for name, value in fields.items():
        setattr(ctx, name, value)
    return ctx


def _notes(ctx: StreamContext) -> list[Any]:
    return [message["content"] for message in ctx.prompt_messages]


@pytest.mark.parametrize(
    "asked",
    ["write me a thesis on climate change", "Напиши эссе о Пушкине", "write an essay on dogs"],
)
@pytest.mark.asyncio
async def test_a_piece_of_writing_asks_for_its_card(asked: str) -> None:
    trace = begin_turn_trace("new")
    ctx = _turn(asked, _read(writes=True, steps=True, names=True))
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.prompt_messages[-2]["content"] == WRITING_CARD_NOTE
    assert ctx.writes_piece
    assert "read.writing_card" in trace.prompt_rules
    # The text is theirs to use: no steps card and no name links in it.
    assert STEPS_FORMAT_HINT not in _notes(ctx) and NAME_LINK_NOTE not in _notes(ctx)


@pytest.mark.parametrize("writes", [False, None], ids=["question", "no-answer"])
@pytest.mark.asyncio
async def test_any_other_message_keeps_its_rules(writes: bool | None) -> None:
    begin_turn_trace("new")
    ctx = _turn("what is a thesis", _read(writes=writes))
    await decide_from_the_read(ctx, _SETTINGS)
    assert not ctx.writes_piece and WRITING_CARD_NOTE not in _notes(ctx)


@pytest.mark.asyncio
async def test_an_email_keeps_its_own_rules() -> None:
    """They say its card, and what to ask when the request is empty."""
    begin_turn_trace("new")
    ctx = _turn("write an email to my boss", _read(writes=True))
    put_the_piece_in_a_card(ctx, _read(writes=True))
    assert ctx.writes_piece and WRITING_CARD_NOTE not in _notes(ctx)


@pytest.mark.parametrize(
    "fields",
    [{"instant_reply": "Hi!"}, {"money": object()}, {"verified_subject": "math"}, {"play": True}],
    ids=["instant", "money-card", "solved", "play"],
)
@pytest.mark.asyncio
async def test_a_turn_the_server_answered_gets_no_card(fields: dict[str, Any]) -> None:
    begin_turn_trace("new")
    ctx = _turn("write it", _read(writes=True), **fields)
    put_the_piece_in_a_card(ctx, _read(writes=True))
    assert not ctx.writes_piece and WRITING_CARD_NOTE not in _notes(ctx)


@pytest.mark.asyncio
async def test_writing_never_takes_ordinary_chats_rules() -> None:
    """Under them the thesis came as loose text (the owner, 2026-12-24)."""

    class _Ordinary:
        def apply(self, _messages: Any) -> Any:
            raise AssertionError("ordinary chat's rules taken")

    begin_turn_trace("new")
    read = _read(writes=True, effort="none")
    ctx = _turn("write me a thesis on dogs", read, ordinary_prompt=_Ordinary())
    decided_turn._take_the_ordinary_prompt(ctx, read)


def test_the_question_goes_with_the_layout_ones_and_reads_at_its_line() -> None:
    assert "writes" in LAYOUT_QUESTIONS
    answers: dict[str, Any] = {
        "subject": {"choice": "everyday"},
        **{name: {"noul": 0.0} for name in ("think", "hard", "live", "asked")},
    }
    assert (decision_fields(answers, has_earlier=False) or {})["writes"] is None
    for odds, expected in ((WRITES_AT, True), (WRITES_AT - 0.01, False)):
        fields = decision_fields({**answers, "writes": {"noul": odds}}, has_earlier=False)
        assert (fields or {})["writes"] is expected


def test_a_copy_card_shows_no_markdown() -> None:
    reply = "Here it is **now**.\n\n```copy\n# Dogs\n\n## Introduction\n\nDogs are **loyal**. #1 pet.\n```"
    assert plain_copy_cards(reply) == (
        "Here it is **now**.\n\n```copy\nDogs\n\nIntroduction\n\nDogs are loyal. #1 pet.\n```"
    )
    code = "```python\n# a comment\n```"
    assert plain_copy_cards(code) == code
    assert settle_loose_draft(reply, "write a readme in markdown") == reply


def test_a_bold_piece_is_carded_when_the_read_says_writing() -> None:
    piece = "**Dogs are loyal friends. They help people every day.**"
    assert settle_loose_draft(piece, "a thesis on dogs", writes=True).startswith("```copy\nDogs")
    assert settle_loose_draft(piece, "a thesis on dogs") == piece.strip("*")
