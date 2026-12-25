"""A piece of writing goes whole in one copy card when the turn's read says the message asks
for one (``chat.writing_turn``), whatever its words or language."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.modules.chat import writing_turn
from app.modules.chat.decision import decided_turn
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.decider_read import WRITES_AT, decision_fields
from app.modules.chat.decision.layout_questions import LAYOUT_QUESTIONS
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.loose_drafts import plain_copy_cards, settle_loose_draft
from app.modules.chat.prompt_constants.format import NAME_LINK_NOTE, STEPS_FORMAT_HINT
from app.modules.chat.prompt_constants.writing import writing_card_note
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.modules.chat.writing_turn import put_the_piece_in_a_card
from app.tests.fakes import isolated_settings

_SETTINGS = isolated_settings()
WRITING_CARD_NOTE = writing_card_note()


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


@pytest.mark.parametrize("read", [None, _read(writes=None)], ids=["no-read", "no-answer"])
@pytest.mark.asyncio
async def test_with_no_answer_the_words_ask_for_the_card(read: TurnDecision | None) -> None:
    """The reader was refused, and "write a short essay about dogs" came as loose text (live,
    2026-12-25)."""
    begin_turn_trace("new")
    ctx = _turn("write a short essay about dogs", read)
    put_the_piece_in_a_card(ctx, read, _SETTINGS)
    assert ctx.writes_piece and WRITING_CARD_NOTE in _notes(ctx)


@pytest.mark.asyncio
async def test_with_no_answer_a_script_is_code() -> None:
    begin_turn_trace("new")
    ctx = _turn("Write a script in Python to sort a list", None)
    put_the_piece_in_a_card(ctx, None, _SETTINGS)
    assert not ctx.writes_piece and WRITING_CARD_NOTE not in _notes(ctx)


@pytest.mark.asyncio
async def test_an_email_keeps_its_own_rules() -> None:
    """They say its card, and what to ask when the request is empty."""
    begin_turn_trace("new")
    ctx = _turn("write an email to my boss", _read(writes=True))
    put_the_piece_in_a_card(ctx, _read(writes=True), _SETTINGS)
    # Nor is it the piece's turn: what it recommends beside the email keeps its links.
    assert not ctx.writes_piece and WRITING_CARD_NOTE not in _notes(ctx)


@pytest.mark.parametrize(
    "fields",
    [
        {"instant_reply": "Hi!"},
        {"money": object()},
        {"verified_subject": "math"},
        {"worked": object()},
        {"solver_unverified": True},
    ],
    ids=["instant", "money-card", "solved", "laid-out", "unverified"],
)
@pytest.mark.asyncio
async def test_a_turn_the_server_answered_gets_no_card(fields: dict[str, Any]) -> None:
    begin_turn_trace("new")
    ctx = _turn("write it", _read(writes=True), **fields)
    put_the_piece_in_a_card(ctx, _read(writes=True), _SETTINGS)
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


@pytest.mark.asyncio
async def test_a_cut_off_text_goes_on_where_it_stopped() -> None:
    """The note asks for the text whole: an essay cut at its length started again, and was cut
    at the same place (review of #3219)."""
    begin_turn_trace("new")
    read = _read(writes=True, resumes=True)
    cut = SimpleNamespace(role="assistant", content="```copy\nDogs", completion="interrupted")
    ctx = _turn("Continue", read, recent_messages=[cut])
    put_the_piece_in_a_card(ctx, read, _SETTINGS)
    assert not ctx.writes_piece and WRITING_CARD_NOTE not in _notes(ctx)
    # The same words after a whole reply ask for a new text.
    cut.completion = "complete"
    put_the_piece_in_a_card(ctx, read, _SETTINGS)
    assert ctx.writes_piece


@pytest.mark.asyncio
async def test_a_spoken_poem_is_said_not_carded() -> None:
    """A voice never says a card: the caller heard one line and no poem."""
    begin_turn_trace("new")
    spoken = _SETTINGS.model_copy(update={"spoken_turn": True})
    ctx = _turn("write me a short poem", _read(writes=True))
    put_the_piece_in_a_card(ctx, _read(writes=True), spoken)
    assert not ctx.writes_piece and WRITING_CARD_NOTE not in _notes(ctx)


@pytest.mark.asyncio
async def test_another_request_beside_the_piece_keeps_its_own_layout() -> None:
    begin_turn_trace("new")
    asked = "Write an essay about climate change. Also recommend five books about climate science."
    ctx = _turn(asked, _read(writes=True, names=True))
    await decide_from_the_read(ctx, _SETTINGS)
    note = writing_card_note(several=True)
    assert ctx.writes_piece and note in _notes(ctx) and NAME_LINK_NOTE in _notes(ctx)
    assert note != WRITING_CARD_NOTE


@pytest.mark.asyncio
async def test_a_text_asked_for_in_markdown_is_asked_for_in_markdown() -> None:
    begin_turn_trace("new")
    ctx = _turn("write an essay about dogs in Markdown, with headings", _read(writes=True))
    put_the_piece_in_a_card(ctx, _read(writes=True), _SETTINGS)
    # A card shows plain text: no note asks for one, and finalize keeps the marks.
    assert not ctx.writes_piece and len(ctx.prompt_messages) == 2
    # Nor is a change to it asked for as plain text.
    said = [SimpleNamespace(role="user", content="write a README in markdown")]
    ctx = _turn("make it shorter", _read(writes=True), recent_messages=said)
    put_the_piece_in_a_card(ctx, _read(writes=True), _SETTINGS)
    assert not ctx.writes_piece and len(ctx.prompt_messages) == 2
    # A new text after it is its own request.
    read = _read(writes=True, follow="none")
    ctx = _turn("write me a thesis on dogs", read, recent_messages=said)
    put_the_piece_in_a_card(ctx, read, _SETTINGS)
    assert ctx.writes_piece


@pytest.mark.parametrize("read", [None, _read(writes=True)], ids=["no-read", "read"])
@pytest.mark.asyncio
async def test_a_text_asked_for_as_json_keeps_its_own_fence(read: TurnDecision | None) -> None:
    begin_turn_trace("new")
    ctx = _turn("Write a short story about a dog as JSON", read)
    put_the_piece_in_a_card(ctx, read, _SETTINGS)
    assert not ctx.writes_piece and WRITING_CARD_NOTE not in _notes(ctx)


@pytest.mark.parametrize(
    ("asked", "expected"),
    [
        ("write an essay in Markdown", True),
        ("essay on dogs, no markdown please", False),
        ("don't use markdown", False),
        ("un essai sans markdown", False),
        ("plain text, not in markdown", False),
        ("write me a thesis on climate change, I don't want it in markdown", False),
        ("dont use markdown", False),
        ("markdown olmadan bir makale yaz", False),
        ("write an essay about Markdown vs HTML", False),
        ("a flyer for our 30% markdown on shoes", False),
        ("write a markdown guide to Paris", True),
        ("Write a Markdown essay about dogs", True),
        ("a flyer for a markdown on shoes", False),
        ("schreib es als Markdown", True),
        ("un essai en markdown", True),
        ("an essay on dogs", False),
        # Their own page with headings: a card holding one is drawn as the reply's text.
        ("translate this:\n## Installation\nRun it", True),
    ],
)
def test_markdown_refused_is_not_asked_for(asked: str, expected: bool) -> None:
    assert writing_turn.writes_markdown(asked) is expected


@pytest.mark.parametrize("marked", ["**Run** npm i", "I am *very* happy"])
@pytest.mark.asyncio
async def test_their_own_marks_stay(marked: str) -> None:
    begin_turn_trace("new")
    asked = f"translate this to Spanish: {marked}"
    ctx = _turn(asked, _read(writes=True))
    put_the_piece_in_a_card(ctx, _read(writes=True), _SETTINGS)
    assert ctx.prompt_messages[-2]["content"] == writing_card_note(own_marks=True)
    card = f"```copy\n{marked}\n```"
    assert settle_loose_draft(card, asked, writes=True) == card


@pytest.mark.parametrize("asked", ["rewrite this: f**k this, f**k that", "2*3*4 and __init__"])
def test_stars_that_mark_nothing_keep_nothing(asked: str) -> None:
    assert not writing_turn.keeps_markdown(asked)


@pytest.mark.asyncio
async def test_a_thesis_of_a_set_length_waits_for_its_read() -> None:
    """Its length closes the steps question, and a picked model leaves the lane alone: nothing
    else waits for the read."""
    begin_turn_trace("new")
    read = _read(writes=True)
    ctx = _turn("write me a thesis on dogs in 300 words", None, model="picked", steps_open=False)
    pending: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    ctx.live_read = pending  # type: ignore[assignment]
    asyncio.get_running_loop().call_later(0.02, pending.set_result, read)
    with patch.object(decided_turn, "asks_steps", return_value=True):
        await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.writes_piece and WRITING_CARD_NOTE in _notes(ctx)


@pytest.mark.parametrize(
    ("fields", "spoken"),
    [
        ({"instant_reply": "Hi!"}, False),
        ({"worked": object()}, False),
        ({}, True),
        ({"lightweight_turn": True}, False),
        ({"play": True}, False),
        ({"user_message_content": "email my boss I'm sick"}, False),
        ({"user_message_content": "write a python function to reverse a list"}, False),
        ({"user_message_content": "give me three cities as JSON"}, False),
    ],
    ids=["instant", "laid-out", "spoken", "light", "play", "email", "code", "json"],
)
@pytest.mark.asyncio
async def test_a_turn_with_no_card_waits_for_none(fields: dict[str, Any], spoken: bool) -> None:
    ctx = _turn("a thesis on dogs in 300 words", None, steps_open=False, **fields)
    settings = _SETTINGS.model_copy(update={"spoken_turn": spoken})
    with patch.object(decided_turn, "asks_steps", return_value=True):
        assert not decided_turn._writing_at_stake(ctx, settings)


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
    reply = "Here it is **now**.\n\n```copy\n# Dogs\n\n## Introduction\n\nDogs are **loyal**, as *we're* ***not***. #1 pet.\n```"
    assert plain_copy_cards(reply) == (
        "Here it is **now**.\n\n```copy\nDogs\n\nIntroduction\n\nDogs are loyal, as we're not. #1 pet.\n```"
    )
    # Code, a card never closed (the reply's own prose may follow in it), and stars that are no
    # bold stay.
    for kept in (
        "```python\n# a comment\n```",
        "Here:\n```copy\nHi there\n\n## Why\nSome **bold** prose.",
        "```copy\nf**k this, f**k that. * one\n2*3*4, 2 ** 3 ** 4\n```",
    ):
        assert plain_copy_cards(kept) == kept
    # Nor on a turn that asked for no writing: a mis-tagged explanation is no card.
    assert settle_loose_draft(reply, "what is a dog?") == reply
    assert "## Introduction" not in settle_loose_draft(reply, "dogs", writes=True)
    assert settle_loose_draft(reply, "write a readme in markdown", writes=True) == reply


def test_underscores_and_a_number_sign_are_the_text_itself() -> None:
    """A form's blanks and code's names were cut from what the user copies."""
    card = "```copy\nDate: ___/___/20__\n# of guests: 40\nCall __init__ in snake_case.\n```"
    assert plain_copy_cards(card) == card


def test_a_bold_piece_is_carded_when_the_read_says_writing() -> None:
    piece = "**Dogs are loyal friends. They help people every day.**"
    assert settle_loose_draft(piece, "a thesis on dogs", writes=True).startswith("```copy\nDogs")
    assert settle_loose_draft(piece, "a thesis on dogs") == piece.strip("*")
