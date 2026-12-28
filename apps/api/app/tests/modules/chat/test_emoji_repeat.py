"""The emoji the last replies signed off on is named beside the message; the reply is never cut.

The 80-message "Friend getting married" chat at "Lots" (2026-11-19) closed the opening line
of 58 replies on 💛; a finalize pass then cut a repeat after it had streamed, and the owner's
banter chat (2026-12-05) read "Ha, a blunt one Sounds like you're in the mood…". Now the
prompt names the emoji and the reply picks another or none.
"""

from __future__ import annotations

import asyncio
from contextvars import copy_context
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest

from app.models.orm import User
from app.modules.chat import emoji_repeat
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.emoji_repeat import (
    closing_emoji,
    drop_on_school_turn,
    repeat_notes,
    repeated_emoji_note,
)
from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES
from app.modules.chat.prompt.prompt_rules import render_rules
from app.modules.chat.prompt.prompt_sections import CONTEXT_SECTIONS, PromptTurn
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.tests.fakes import isolated_settings

_NOTE = (
    "Your last replies ended a sentence on 😄. Choose a different emoji that fits this reply, "
    "or none."
)


def _exchange(*replies: str) -> list[SimpleNamespace]:
    rows = []
    for reply in replies:
        rows += [
            SimpleNamespace(role="user", content="and then?"),
            SimpleNamespace(role="assistant", content=reply),
        ]
    return rows


def _pairs(*replies: str) -> list[tuple[str, str]]:
    return [(row.role, row.content) for row in _exchange(*replies)]


@pytest.mark.parametrize(
    ("text", "closing"),
    [
        ("That's a big step. 💛 Her mom is 62.", ["💛"]),
        ("Congrats! 🎉", ["🎉"]),
        ("That's exciting 💍 Do you know when?", ["💍"]),
        ("Ouch, that's a rude one 😄 Fair enough. Still here. 😄", ["😄"]),
        # Leading a heading, a list item or a label is where "Lots" puts one: not a sign-off.
        ("## 💛 Heading\n1. 💧 **Drink water** — every day.\n**💛 Label:** text", []),
        ("😂 Ha, okay.", []),
        # Inside a sentence, in a table row, in code or a fence: not closing anything.
        ("I love 💛 you all.", []),
        ("| a 💛 |\n`x 💛`\n```\nok 💛\n```", []),
        # A list item, a quote, and a mark that grades or compares (review, 2026-11-19).
        ("- Battery: 20 hours ✅\n- Price: $999 ❌\n> Nice. 💛", []),
        ("Step one is right. ✓ Step two is not. ✗", []),
    ],
)
def test_closing_emoji_reads_only_sentence_ends(text: str, closing: list[str]) -> None:
    assert closing_emoji(text) == closing


@pytest.mark.parametrize(
    "replies",
    [
        ("Okay. 😄 Take care.", "I hear you. 😄"),
        # One of the last two is enough: the replay alternated it.
        ("Okay. 😄 Take care.", "I hear you."),
        ("I hear you.", "Okay. 😄"),
    ],
)
def test_a_sign_off_one_of_the_last_two_replies_used_is_named(replies: tuple[str, ...]) -> None:
    assert repeated_emoji_note(_pairs(*replies)) == _NOTE


def test_the_latest_replys_emoji_come_first() -> None:
    note = repeated_emoji_note(_pairs("Fine. 💛", "Okay. 🎉 Sure. 💛"))
    assert note is not None and note.startswith("Your last replies ended a sentence on 🎉 💛.")


@pytest.mark.parametrize(
    "replies",
    [
        # Three replies back is long enough ago.
        ("Fine. 💛", "Okay.", "I hear you."),
        # One leading a label or heading is not a sign-off.
        ("1. 💛 **Ask her** — today.", "## 💛 Plans"),
        # No reply yet.
        (),
    ],
)
def test_no_note_without_a_recent_sign_off(replies: tuple[str, ...]) -> None:
    assert repeated_emoji_note(_pairs(*replies)) is None


@pytest.mark.parametrize(
    ("query", "emoji_use", "followup", "noted"),
    [
        ("Lol", "more", False, True),
        ("Lol", None, False, True),
        # No emoji at all, nor on a school question or a subject's follow-up.
        ("Lol", "off", False, False),
        ("Which is a noble gas? A) Neon B) Iron C) Salt D) Water", "more", False, False),
        ("Lol", "more", True, False),
        # An emoji of the user's, or an exercise beside another request, keeps the setting:
        # the reply may carry emoji (``emoji_placement.reply_takes_no_emoji``), so the note.
        ("Which is a noble gas? A) Neon B) Iron C) Salt D) Water 😅", "more", False, True),
        ("Lol 😅", "more", True, True),
        # A lesson places its own emoji.
        ("Teach me Python dictionaries", "more", False, False),
    ],
)
def test_the_note_only_where_a_reply_may_carry_emoji(
    query: str, emoji_use: str | None, followup: bool, noted: bool
) -> None:
    exchange = _exchange("Ouch, that's a rude one 😄 Fair enough.")
    noted_now = repeat_notes(query, exchange, emoji_use, multi=False, followup=followup)
    assert bool(noted_now) is noted


def test_the_note_goes_after_the_history_and_is_traced() -> None:
    """A context section: after the history, so the cached prefix is the same turn to turn,
    and the turn's trace names it."""
    turn = SimpleNamespace(
        query="Lol",
        exchange=_exchange("Ha, glad that got a laugh 😄 Careful, though."),
        user=SimpleNamespace(emoji_use="more"),
        multi=False,
        followup=None,
    )
    section = next(rule for rule in CONTEXT_SECTIONS if rule.name == "emoji_repeat")

    def render() -> tuple[list[str], list[str]]:
        trace = begin_turn_trace("new")
        built = render_rules([section], cast(PromptTurn, turn), table="context")
        return built, trace.prompt_rules

    assert copy_context().run(render) == ([_NOTE], ["context.emoji_repeat"])


def test_no_finalize_pass_cuts_a_repeated_emoji() -> None:
    assert "emoji_repeat" not in {finalize_pass.name for finalize_pass in FINALIZE_PASSES}


@pytest.mark.parametrize("school", [True, False])
def test_a_school_question_after_all_loses_the_note(
    monkeypatch: pytest.MonkeyPatch, school: bool
) -> None:
    """The read calls the turn a school question: its reply takes no emoji, so no note."""
    monkeypatch.setattr(emoji_repeat, "reply_takes_no_emoji", lambda _ctx, _settings: school)
    context = f"Reply in English.\n\n{_NOTE}"
    ctx = SimpleNamespace(
        prompt_messages=[
            {"role": "system", "content": "Rules."},
            {"role": "system", "content": context},
            {"role": "system", "content": _NOTE},
            {"role": "user", "content": "do it"},
        ]
    )

    def drop() -> list[str]:
        trace = begin_turn_trace("new")
        drop_on_school_turn(ctx, None)  # type: ignore[arg-type]
        return trace.prompt_rules

    rules = copy_context().run(drop)
    contents = [message["content"] for message in ctx.prompt_messages]
    if school:
        assert contents == ["Rules.", "Reply in English.", "do it"]
        assert rules == ["read.no_emoji_repeat", "read.no_emoji_repeat"]
    else:
        assert contents == ["Rules.", context, _NOTE, "do it"]
        assert rules == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("subject", "kept"), [("maths", False), ("everyday", True)])
async def test_the_turns_read_drops_the_note_on_a_school_question(subject: str, kept: bool) -> None:
    """``decide_from_the_read`` drops the note once the read calls the turn maths."""
    content = "and the other one?"
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[
            {"role": "system", "content": f"Reply in English.\n\n{_NOTE}"},
            {"role": "user", "content": content},
        ],
        run_title=False,
        user_message_content=content,
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan="pro", emoji_use="more")
    read = TurnDecision.model_validate({"live": False, "subject": subject, "think": False})
    done: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    done.set_result(read)
    ctx.live_read = done  # type: ignore[assignment]
    await decide_from_the_read(ctx, isolated_settings())
    assert (_NOTE in ctx.prompt_messages[0]["content"]) is kept


@pytest.mark.parametrize(
    ("query", "followup", "multi", "noted"),
    [
        # A subject's follow-up ("and b?" after a maths reply) is a school question.
        ("and b?", "math", False, False),
        # A textbook exercise beside another request keeps the user's setting.
        ("Which is a noble gas? A) Neon B) Iron C) Salt D) Water", None, True, True),
        ("Which is a noble gas? A) Neon B) Iron C) Salt D) Water", None, False, False),
    ],
)
def test_the_section_passes_the_turns_follow_up_and_plan(
    query: str, followup: str | None, multi: bool, noted: bool
) -> None:
    turn = SimpleNamespace(
        query=query,
        exchange=_exchange("Ha, glad that got a laugh 😄 Careful, though."),
        user=SimpleNamespace(emoji_use="more"),
        multi=multi,
        followup=followup,
    )
    section = next(rule for rule in CONTEXT_SECTIONS if rule.name == "emoji_repeat")
    assert bool(section.render(cast(PromptTurn, turn))) is noted


@pytest.mark.parametrize("level", ["off", "some", "more"])
def test_every_emoji_level_says_never_to_send_their_face_back(level: str) -> None:
    """An eye-roll the user wrote is never sent back, at any level, and the note beside the
    message at "more" says so too (review 2 of #3042)."""
    from app.modules.chat.response_tone import EMOJI_HINTS, EMOJI_NOT_THEIRS, emoji_note

    assert EMOJI_NOT_THEIRS in EMOJI_HINTS[level]
    if level == "more":
        assert EMOJI_NOT_THEIRS in str(emoji_note(level, ""))


@pytest.mark.parametrize("memory", ["", "Prefers replies without emojis"])
def test_a_school_question_loses_the_emoji_settings_note(
    monkeypatch: pytest.MonkeyPatch, memory: str
) -> None:
    """Told "plenty" beside the message, a quiz talked itself out of it aloud (2026-12-28)."""
    from app.modules.chat.response_tone import emoji_note

    monkeypatch.setattr(emoji_repeat, "reply_takes_no_emoji", lambda _ctx, _settings: True)
    note = emoji_note("more", memory)
    ctx = SimpleNamespace(
        prompt_messages=[
            {"role": "system", "content": f"No recap.\n\n{note}\n\nReply in English."},
            {"role": "user", "content": "quiz me on derivatives"},
        ]
    )
    drop_on_school_turn(ctx, None)  # type: ignore[arg-type]
    assert ctx.prompt_messages[0]["content"] == "No recap.\n\nReply in English."
