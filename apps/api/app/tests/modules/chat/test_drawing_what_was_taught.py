"""A picture of "it" is drawn from what the replies taught when the user wrote no maths."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from app.modules.chat import drawing_turn
from app.modules.chat.turn_prep.context import StreamContext


def _ctx(*rows: tuple[str, str]) -> StreamContext:
    messages = [SimpleNamespace(role=role, content=content) for role, content in rows]
    return cast(StreamContext, SimpleNamespace(recent_messages=messages, regenerate_backup=None))


def test_the_last_two_replies_stand_for_it_when_the_user_wrote_no_maths() -> None:
    """ "show it on a graph" after "what even is a derivative?" and "nope still lost": the
    first reply's y = x² at x = 3, the second's speedometer (QA chat, 2026-12-12)."""
    ctx = _ctx(
        ("user", "what even is a derivative?"),
        ("assistant", "Take f(x) = x^2: at x = 3 the slope is 6."),
        ("user", "nope still lost"),
        ("assistant", "Think of a car's speedometer."),
    )
    texts = ["can you show it on a graph", "nope still lost", "what even is a derivative?"]
    taught = drawing_turn._what_the_reply_taught(ctx, texts)
    assert taught is not None and "x^2" in taught and "speedometer" in taught


def test_a_user_who_wrote_maths_keeps_the_picture_to_their_own_problem() -> None:
    """ "can u show me a picture" after 40 tickets at $8 and $5: the user's problem, never the
    reply's (the guard of 2026-11-22 stands)."""
    ctx = _ctx(("user", "40 tickets at $8 and $5"), ("assistant", "Let a + c = 40 …"))
    assert drawing_turn._what_the_reply_taught(ctx, ["show me", "40 tickets at $8"]) is None
