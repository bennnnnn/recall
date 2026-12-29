"""Ordinary chat's shorter rules (``ordinary_prompt``): rendered for a turn whose words ask for
no shape of their own, and sent only when the turn's read calls it everyday chat."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.models.orm import User
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.ordinary_prompt import OrdinaryPrompt, is_ordinary
from app.modules.chat.prompt.prompt_format import _style_format_hints, asks_no_shape
from app.modules.chat.prompt_constants import (
    CLARIFICATION_HINT,
    CLARIFY_CARD_HINT,
    COPY_DELIVERABLE_HINT,
    FORMAT_CONTRACT,
    MATH_FENCE_SAFETY_HINT,
    NON_DRAFT_TURN_HINT,
    PRIVACY_HINT,
    UNIVERSAL_FORMAT_BASELINE,
)
from app.modules.chat.prompt_constants.care import DISTRESS_RULE
from app.modules.chat.prompt_constants.everyday import EVERYDAY_LAYOUT, EVERYDAY_RULES
from app.modules.chat.prompt_constants.format import OWN_LIFE_LAYOUT, READER_NOTE
from app.modules.chat.turn_prep.context import RegenerateBackup, StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.tests.fakes import isolated_settings
from app.tests.modules.chat.test_prompt_golden import _CASES, _DEFAULTS, render, resolve

_SETTINGS = isolated_settings()
_FULL_ONLY = (
    FORMAT_CONTRACT,
    UNIVERSAL_FORMAT_BASELINE,
    COPY_DELIVERABLE_HINT,
    CLARIFICATION_HINT,
    PRIVACY_HINT,
    NON_DRAFT_TURN_HINT,
    MATH_FENCE_SAFETY_HINT,
)


def _hints(text: str, *, ordinary: bool) -> list[str]:
    return _style_format_hints(
        query_text=text,
        is_day_plan=False,
        minimal_personal_context=False,
        image_search_enabled=True,
        ordinary=ordinary,
    )


@pytest.mark.parametrize(
    "text",
    [
        "hey whats a good quick dinner idea",
        "how do I ask for a raise at my job?",
        "compare netflix hulu and disney plus in a table",
        "what is the best country",
    ],
)
def test_a_plain_turn_keeps_only_what_its_words_ask_for(text: str) -> None:
    full, ordinary = _hints(text, ordinary=False), _hints(text, ordinary=True)
    assert not any(hint in ordinary for hint in _FULL_ONLY)
    # What the turn's words asked for stays: its layout, the tap card, the photo.
    assert [hint for hint in full if hint not in _FULL_ONLY] == ordinary


def test_the_card_rule_stays_where_a_card_may_ask() -> None:
    assert CLARIFY_CARD_HINT in _hints("what is the best country", ordinary=True)


def test_a_school_exercise_keeps_its_note_and_a_plain_question_does_not() -> None:
    """Multiple choice outside maths, physics and chemistry is everyday chat to the read."""
    from app.modules.chat.message_notes import message_notes
    from app.modules.chat.prompt_constants.school_question import (
        FACTUAL_QUESTION_NOTE,
        school_question_hint,
    )

    user = SimpleNamespace(emoji_use=None, response_tone=None, custom_instructions=None)
    choice = (
        "Which of the following is the capital of France? (a) London (b) Paris (c) Rome (d) Madrid"
    )
    note = school_question_hint(choice)
    assert note is not None
    notes = message_notes(choice, [], user, ordinary=True)
    assert note in notes and EVERYDAY_LAYOUT in notes
    plain = message_notes("What is the capital of France?", [], user, ordinary=True)
    assert FACTUAL_QUESTION_NOTE not in plain


def test_a_question_from_their_own_life_is_laid_out_to_scan_under_both_prompts() -> None:
    # "Should I withdraw?" got a page of plain prose, laid out like banter (owner, 2026-12-29).
    assert OWN_LIFE_LAYOUT in EVERYDAY_LAYOUT
    assert OWN_LIFE_LAYOUT in READER_NOTE
    # Banter, and news or a feeling with nothing asked, stay plain lines.
    assert "without asking anything: a few plain lines" in EVERYDAY_LAYOUT
    assert "with nothing asked, is a conversation" in READER_NOTE


def _shapeless(text: str) -> bool:
    return asks_no_shape(
        text,
        is_day_plan=False,
        minimal_personal_context=False,
        compact=False,
        lesson=None,
        outline_pick=False,
        lesson_after_gap=False,
        prior_messages=None,
        multi=False,
        resuming=False,
    )


@pytest.mark.parametrize(
    "text",
    [
        "write an email to my landlord about the broken heater",
        "teach me python",
        "make a bar chart of the population of the 5 largest countries",
        "draw a flowchart of how a bill becomes law in the US",
        "solve 2x + 5 = 17",
        "what can you do",
        "explain this code:\n```python\ndef f(x):\n    return x + 1\n```",
        "Quiz me on the planets of the solar system",
        "proofread this: their going to the store",
    ],
)
def test_a_turn_with_a_shape_of_its_own_keeps_every_rule(text: str) -> None:
    assert not _shapeless(text)
    assert _shapeless("hey whats a good quick dinner idea")


_BUILT = ("stable", "full rules", "context")
_EVERYDAY = ("everyday rules", "short rules", "short context")


def _messages(context: str = "context") -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": "stable"},
        {"role": "system", "content": "full rules"},
        {"role": "user", "content": "stable"},
        {"role": "system", "content": context},
        {"role": "user", "content": "hey whats a good quick dinner idea"},
    ]


def test_the_three_messages_take_the_place_of_those_built() -> None:
    swap = OrdinaryPrompt(built=_BUILT, everyday=_EVERYDAY)
    swapped = swap.apply(_messages())
    assert swapped is not None
    assert [message["content"] for message in swapped] == [
        "everyday rules",
        "short rules",
        "stable",
        "short context",
        "hey whats a good quick dinner idea",
    ]
    # One changed since it was built: the full prompt stands whole, never half of each.
    assert swap.apply(_messages("context and a note")) is None
    assert OrdinaryPrompt(built=_BUILT).apply(_messages()) is None


def _read(**fields: Any) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": "everyday", "think": False, **fields}
    )


@pytest.mark.parametrize(
    ("read", "ordinary"),
    [
        (_read(), True),
        (_read(think=True), True),
        (_read(picture="photo"), True),
        (_read(work=False), True),
        (_read(think=True, hard=True), False),
        (_read(subject="maths"), False),
        (_read(subject="code"), False),
        (_read(subject="money"), False),
        (_read(work=True), False),
        (_read(picture="diagram"), False),
        (_read(picture="image"), False),
        (TurnDecision(live=False), False),
    ],
)
def test_only_everyday_chat_by_the_read_is_ordinary(read: TurnDecision, ordinary: bool) -> None:
    assert is_ordinary(read) is ordinary


def _done(read: TurnDecision | None) -> asyncio.Future[Any]:
    future: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
    future.set_result(read)
    return future


def _ctx(read: TurnDecision | None) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=_messages(),
        run_title=False,
        user_message_content="hey whats a good quick dinner idea",
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan="free")
    ctx.auto_routed, ctx.thinking = True, "off"
    ctx.recent_messages = []
    ctx.live_read = _done(read)  # type: ignore[assignment]
    ctx.ordinary_prompt = OrdinaryPrompt(built=_BUILT, everyday=_EVERYDAY)
    return ctx


@pytest.mark.asyncio
async def test_an_everyday_read_sends_the_short_rules() -> None:
    trace = begin_turn_trace("new")
    ctx = _ctx(_read())
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.prompt_messages[1]["content"] == "short rules"
    assert ctx.prompt_messages[0]["content"] == "everyday rules"
    assert "read.ordinary_prompt" in trace.prompt_rules


@pytest.mark.parametrize(
    "read", [None, _read(subject="physics"), _read(think=True, hard=True), _read(work=True)]
)
@pytest.mark.asyncio
async def test_no_read_or_another_answer_keeps_the_full_rules(read: TurnDecision | None) -> None:
    ctx = _ctx(read)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.prompt_messages[1]["content"] == "full rules"


@pytest.mark.parametrize("escalate", [True, False])
@pytest.mark.asyncio
async def test_a_regenerate_or_a_dispute_keeps_the_full_rules(escalate: bool) -> None:
    ctx = _ctx(_read())
    if escalate:
        ctx.thinking = "escalate"
    else:
        ctx.regenerate_backup = RegenerateBackup(content="old", model=None, message_id=uuid4())
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.prompt_messages[1]["content"] == "full rules"


@pytest.mark.parametrize(("draft", "ordinary"), [(True, False), (False, True)])
@pytest.mark.asyncio
async def test_a_change_to_the_draft_before_keeps_the_drafting_rules(
    draft: bool, ordinary: bool
) -> None:
    """ "In Amharic" after an ```email draft: the read calls it everyday chat and a change,
    and the drafting rules stay; a change to a reply with no draft may still be short
    (Gemini review, #2540)."""
    ctx = _ctx(_read(follow="change"))
    reply = "Here it is:\n\n```email\nSubject: Hi\n\nDear Sam,\n```" if draft else "Sure!"
    ctx.recent_messages = [
        SimpleNamespace(role="user", content="write an email to Sam"),
        SimpleNamespace(role="assistant", content=reply),
    ]
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.prompt_messages[1]["content"] == ("short rules" if ordinary else "full rules")


def _golden(case_id: str) -> dict[str, Any]:
    return next(case for case in _CASES if case["id"] == case_id)


@pytest.mark.asyncio
async def test_the_first_message_is_one_text_and_the_crisis_rule_stays() -> None:
    """A provider's cache serves it to the next user only when nothing in it differs:
    ``render`` holds the first message to ``EVERYDAY_RULES`` on every golden turn."""
    for query in ("how do I ask for a raise at my job?", "best names for a cat"):
        case = _golden("branch:steps-career")
        kwargs = {**case.get("kwargs", {}), "query_text": query}
        _built, out = await render(resolve({**case, "kwargs": kwargs}, _DEFAULTS))
        context = str(out["ordinary_context"])
        # The crisis rule stays whole, and the layout is said once, beside the message.
        assert DISTRESS_RULE in context
        assert EVERYDAY_LAYOUT in context
        assert READER_NOTE not in context
    assert len(EVERYDAY_RULES) < 5300


@pytest.mark.asyncio
async def test_the_switch_off_builds_no_ordinary_rules() -> None:
    case = _golden("branch:steps-career")
    _messages, out = await render(resolve(case, _DEFAULTS))
    assert "ordinary" in out
    off = {**case, "settings": {**case.get("settings", {}), "ordinary_prompt_enabled": False}}
    _messages, out = await render(resolve(off, _DEFAULTS))
    assert "ordinary" not in out


@pytest.mark.parametrize(
    "case_id",
    [
        "branch:brief-profile-fact",
        "battery:personal-capabilities",
        "battery:multi-compare-and-install",
    ],
)
@pytest.mark.asyncio
async def test_a_question_about_the_user_or_several_requests_has_none(case_id: str) -> None:
    _messages, out = await render(resolve(_golden(case_id), _DEFAULTS))
    assert "ordinary" not in out


@pytest.mark.parametrize(
    ("query", "ordinary"),
    [
        ("how do I ask for a raise at my job?", True),
        ("remind me to call mom tomorrow at 5pm", False),
        ("set an alarm for 7", False),
        ("can you remind me to stretch at 3pm", False),
        ("what's my email?", False),
        ("switch to dark mode", True),
    ],
)
@pytest.mark.asyncio
async def test_a_reminder_or_the_users_email_keeps_the_full_rules(
    query: str, ordinary: bool
) -> None:
    case = _golden("branch:steps-career")
    asked = {**case, "kwargs": {**case.get("kwargs", {}), "query_text": query}}
    _messages, out = await render(resolve(asked, _DEFAULTS))
    assert ("ordinary" in out) is ordinary
