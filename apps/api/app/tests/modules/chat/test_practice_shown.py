"""A practice problem's working, asked for, is laid out as the chat first worked a problem (the
owner's chat, 2026-12-15: "Show me how" after "D" got "said the plain way")."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest

from app.core import readings
from app.core.config import Settings
from app.models.orm import User
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.decider_read import decision_fields
from app.modules.chat.decision.instant_by_read import instant_reply_by_read
from app.modules.chat.decision.lesson_questions import lesson_questions, no_lesson_asked
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.practice_open import SHOWS_WORKING, open_practice_card
from app.modules.chat.practice_shown import (
    asks_the_working,
    practice_to_show,
    shows_the_practice,
    work_the_practice,
)
from app.modules.chat.prompt_constants.conversation import FOLLOW_NOTES
from app.modules.chat.prompt_constants.practice import SHOW_PRACTICE_WORKING
from app.modules.chat.prompt_constants.reply_missed import REPLY_HOW_HINT
from app.modules.chat.turn_prep import StreamContext

_SETTINGS = Settings(_env_file=None)  # type: ignore[call-arg]
_QUESTION = "A bus travels 180 kilometers in 4 hours. What is the average speed of the bus?"


def _card(question: str = _QUESTION, *, plain: bool = True) -> str:
    body = {
        "label": "Exercise 1",
        "question": question,
        "options": ["36 km/h", "72 km/h", "40 km/h", "45 km/h"],
        "answer": 3,
        "explanation": "v = 180 km ÷ 4 h = 45 km/h",
        **({"plain": True} if plain else {}),
    }
    return f"Here's one for you to try!\n\n```quiz\n{json.dumps(body)}\n```\n"


_WORKED = (
    "**Given**\n$d = 60\\,\\mathrm{km}$\n\n**Answer**\n\n```answer\nverified: true\n"
    "20\\,\\mathrm{km/h}\n```\n\nWant to try a similar problem?"
)
_GRADED = "Correct! The bus covers **45 km/h**: 180 km ÷ 4 h = 45 km/h. Want a trickier one?"


def _rows(*replies: str, pick: str = "D") -> list[Any]:
    rows: list[Any] = [SimpleNamespace(role="user", content="A cyclist travels 60 km in 3 h?")]
    for reply in replies:
        rows += [
            SimpleNamespace(role="assistant", content=reply),
            SimpleNamespace(role="user", content=pick if "```quiz" in reply else "…"),
        ]
    return rows[:-1]


@pytest.mark.parametrize(
    ("replies", "open_"),
    [
        ((_WORKED, _card()), True),  # right after the card, no answer yet
        ((_WORKED, _card(), _GRADED), True),  # after its grade
        ((_WORKED, _card(), "Not quite: 180 ÷ 4 is 45 km/h, not 72."), True),  # a wrong one
        ((_WORKED,), False),  # no practice set
        ((_WORKED, _card(), "Correct! 🎉 Want a harder one?"), True),
        ((_WORKED, _card(plain=False)), False),  # a lesson's card
        ((_WORKED, _card() + _card("A car travels 100 km in 2 h. Its speed?")), False),
        ((_card(), _GRADED, "Sure, here is a poem."), False),  # two replies on
    ],
)
def test_the_practice_problem_a_chat_is_on(replies: tuple[str, ...], open_: bool) -> None:
    card = open_practice_card(_rows(*replies))
    assert (card is not None and card.question == _QUESTION) is open_


def test_the_read_is_asked_only_while_a_practice_problem_is_open() -> None:
    asked = lesson_questions(_rows(_WORKED, _card(), _GRADED)) or {}
    assert _QUESTION in asked[SHOWS_WORKING]["instructions"]
    assert no_lesson_asked(asked)  # a how-to after the grade is still asked the steps question
    assert SHOWS_WORKING not in (lesson_questions(_rows(_WORKED)) or {})
    base = {
        "subject": {"choice": "physics"},
        **{name: {"noul": 0.0} for name in ("think", "hard", "live", "asked")},
    }
    assert (decision_fields(base, has_earlier=True) or {})["shows_working"] is None
    for odds, shown in ((0.9, True), (0.1, False)):
        answers = {**base, SHOWS_WORKING: {"noul": odds}}
        assert (decision_fields(answers, has_earlier=True) or {})["shows_working"] is shown


def _read(**fields: Any) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "think": False, "subject": "physics", "picture": "none", **fields}
    )


@pytest.mark.parametrize(
    ("fields", "asks"),
    [
        ({"follow": "accept", "shows_working": True}, True),  # "Show me how" after an offer
        ({"follow": "explain", "shows_working": False}, False),  # its own question decides
        ({"follow": "explain"}, True),  # unanswered: the follow says so
        ({"follow": "solve"}, True),
        ({"follow": "practice"}, False),  # "yes", "show me another one"
        ({"follow": "answer"}, False),  # "D"
        ({"follow": "explain", "subject": "everyday", "shows_working": True}, False),
        ({"follow": "draw", "picture": "photo", "shows_working": True}, False),
    ],
)
def test_the_read_says_whether_the_working_is_asked(fields: dict[str, Any], asks: bool) -> None:
    assert asks_the_working(_read(**fields)) is asks
    assert not asks_the_working(None)


@pytest.mark.asyncio
async def test_the_turn_takes_the_practice_problem_when_the_read_asks_it() -> None:
    rows = _rows(_WORKED, _card(), _GRADED)
    for read, problem in ((_read(follow="explain"), _QUESTION), (_read(follow="accept"), None)):
        readings.begin_turn()
        kept: asyncio.Future[TurnDecision | None] = asyncio.get_running_loop().create_future()
        kept.set_result(read)
        readings.keep_for_turn(readings.LIVE_READ, kept)
        selected = await practice_to_show(_SETTINGS, rows)
        assert (selected.problem if selected else None) == problem
    readings.begin_turn()  # no read kept: nothing waits, nothing is taken
    assert await practice_to_show(_SETTINGS, rows) is None


def _turn(
    problem: str | None, *, read: TurnDecision, replies: tuple[str, ...], **fields: Any
) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[
            {"role": "system", "content": f"Rules. {REPLY_HOW_HINT}"},
            {"role": "user", "content": "Show me how"},
        ],
        run_title=False,
        user_message_content="Show me how",
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan="pro")
    ctx.recent_messages = _rows(*replies)
    ctx.followup_problem = problem
    future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    future.set_result(read)
    ctx.live_read = cast("Any", future)
    for name, value in fields.items():
        setattr(ctx, name, value)
    return ctx


@pytest.mark.asyncio
async def test_the_shown_working_follows_the_first_working_never_the_explain_note() -> None:
    """The bus solved as typed, and the model told to lay it out as the cyclist was: no
    "say it again, plainer" note, no hint asking a "how" answered briefly."""
    ctx = _turn(_QUESTION, read=_read(follow="explain"), replies=(_WORKED, _card(), _GRADED))
    await decide_from_the_read(ctx, _SETTINGS)
    said = "\n".join(str(message["content"]) for message in ctx.prompt_messages)
    assert SHOW_PRACTICE_WORKING.format(problem=_QUESTION) in said
    assert FOLLOW_NOTES["explain"] not in said
    assert REPLY_HOW_HINT not in said
    # Any other problem the line followed up is no practice working.
    other = _turn("Solve 2x + 3 = 11", read=_read(follow="explain"), replies=(_WORKED, _card()))
    assert not shows_the_practice(other)
    assert not work_the_practice(other)


@pytest.mark.asyncio
async def test_the_servers_own_layout_stays_for_a_practice_working() -> None:
    """The first problem was the server's own layout; so is its practice problem's working,
    where an explain read lets any other instant reply go to the model."""
    shown = _turn(
        _QUESTION,
        read=_read(follow="explain", plain_working=True),
        replies=(_WORKED, _card(), _GRADED),
        instant_reply="**Given** …",
        verified_subject=SimpleNamespace(subject="physics"),
    )
    await instant_reply_by_read(shown, _SETTINGS)
    assert shown.instant_reply == "**Given** …"
    other = _turn(
        "A ball falls 20 m. How long?",
        read=_read(follow="explain"),
        replies=(_WORKED,),
        instant_reply="**Given** …",
        verified_subject=SimpleNamespace(subject="physics"),
    )
    await instant_reply_by_read(other, _SETTINGS)
    assert other.instant_reply is None


@pytest.mark.parametrize("question", ["What is 12 × 3?", "Show me how"])
def test_a_different_question_or_worked_reply_closes_the_card(question: str) -> None:
    assert open_practice_card(_rows(_card(), "12 × 3 = 36 km/h", pick=question)) is None


@pytest.mark.parametrize(
    ("option", "pick"),
    [("4.5 m/s", "4,5 m/s"), ("1200 m", "1 200 m"), ("4.5 m/s", "4.50 m/s"), ("4.5 m/s", "4,50")],
)
def test_localized_option_selection_survives_a_short_grade(option: str, pick: str) -> None:
    assert open_practice_card(_rows(_card().replace("45 km/h", option), "Correct !", pick=pick))


@pytest.mark.asyncio
async def test_extra_requirements_get_the_model_and_keep_the_verified_result() -> None:
    ctx = _turn(
        _QUESTION,
        read=_read(shows_working=True, plain_working=False),
        replies=(_card(),),
        instant_reply="45 km/h",
        verified_subject=SimpleNamespace(subject="physics"),
    )
    await instant_reply_by_read(ctx, _SETTINGS)
    assert ctx.instant_reply is None
    assert ctx.verified_subject is not None


@pytest.mark.asyncio
async def test_missing_practice_read_keeps_the_posed_followup_note() -> None:
    from app.modules.chat.follow_up_read import _reads_its_own_way

    ctx = _turn(_QUESTION, read=_read(), replies=(_card(),), live_read=None)
    assert not _reads_its_own_way(ctx)


@pytest.mark.asyncio
async def test_requested_units_survive_turn_preparation_and_stream_decisions(fake_redis) -> None:
    from unittest.mock import AsyncMock, patch

    from app.modules.chat.turn_prep import context as turn_context
    from app.modules.chat.turn_prep.context import (
        build_stream_prompt_context,
        stream_context_from_bundle,
    )
    from app.modules.chat.turn_prep.request import TurnRequest
    from app.modules.physics.fence import validate_physics_fences
    from app.services.solving import VerifiedPhysicsBlock
    from app.tests.modules.chat.test_turn_prep_parallel import (
        _make_chat,
        _make_user,
        _slim_turn_mode,
    )

    user, chat = _make_user(), _make_chat()
    line = "Show me how, with the answer in m/s"
    rows = _rows(_card(), "Correct! D is right.")
    messages = [{"role": row.role, "content": row.content} for row in rows]
    messages.append({"role": "user", "content": line})
    request = TurnRequest(
        user_id=user.id,
        chat_id=chat.id,
        content=line,
        model="free-chat",
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
        recent_messages=rows,
        prior_count=len(rows),
        user=user,
        chat=chat,
        turn_mode=_slim_turn_mode(),
    )
    settings = _SETTINGS.model_copy(update={"mock_llm_enabled": True})
    readings.begin_turn()
    future = asyncio.get_running_loop().create_future()
    future.set_result(_read(follow="explain", shows_working=True, plain_working=False))
    readings.keep_for_turn(readings.LIVE_READ, future)
    with (
        patch.object(
            turn_context,
            "build_prompt_messages",
            AsyncMock(return_value=messages),
        ),
        patch("app.services.model_health.enrich_models_health", AsyncMock(return_value={})),
    ):
        bundle = await build_stream_prompt_context(request, settings, fake_redis)
    ctx = stream_context_from_bundle(
        bundle,
        user_id=user.id,
        chat_id=chat.id,
        model=request.model,
        user_message_content=line,
        reserved_tokens=100,
        user=user,
        prior_count=len(rows),
        run_title=len(rows) == 0,
    )
    ctx.live_read = cast("Any", future)
    assert ctx.followup_problem == _QUESTION
    assert isinstance(ctx.verified_subject, VerifiedPhysicsBlock)
    assert "12.5" in (ctx.verified_subject.canonical_answer or "")
    assert "km" not in (ctx.verified_subject.canonical_answer or "")
    saved = validate_physics_fences(
        "The speed is 12.5 m/s.", verified=ctx.verified_subject, user_text=line
    )
    answer = saved.split("```answer", 1)[1].split("```", 1)[0]
    assert "12.5" in answer and "m/s" in answer and "km" not in answer
    await instant_reply_by_read(ctx, settings)
    assert ctx.instant_reply is None
    await decide_from_the_read(ctx, settings)
    assert {"role": "user", "content": line} in ctx.prompt_messages
    assert any(
        SHOW_PRACTICE_WORKING.format(problem=_QUESTION) in m["content"] for m in ctx.prompt_messages
    )
