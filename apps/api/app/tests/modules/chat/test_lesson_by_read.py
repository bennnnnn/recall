"""A lesson is what the message asks for, not what its words look like.

Round 2 (sofia, 2026-12-06): "enséñame una foto de la plaza mayor de chinchón" (Spanish
"show me", also "teach me") got "### Lesson 1" and a quiz in place of the photo (#37), while
"my textbook is in english so lets do this in english. teach me osmolarity vs osmolality"
got a two-sentence answer and no lesson: its opening read as a disclosure only (#44).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from app.core.config import Settings
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.lesson.lesson_layout import (
    no_lesson_for_a_picture,
    prompt_lesson_layout,
    without_lesson,
)
from app.modules.chat.prompt.prompt_format import _style_format_hints
from app.modules.chat.prompt_constants import PERSONAL_DISCLOSURE_HINT, TEACHING_HINT
from app.modules.chat.prompt_constants.teaching import TEACH_CONTRACT
from app.modules.chat.turn_prep.context import StreamContext

_PHOTO_ASK = "enséñame una foto de la plaza mayor de chinchón"


def _ctx(line: str) -> SimpleNamespace:
    prompt = [
        {"role": "system", "content": f"Rules.\n\n{TEACHING_HINT}\n\nMore rules."},
        {"role": "system", "content": TEACH_CONTRACT},
        {"role": "user", "content": line},
    ]
    return SimpleNamespace(prompt_messages=prompt, user_message_content=line)


def _read(picture: str) -> TurnDecision:
    return TurnDecision.model_validate({"live": False, "subject": "everyday", "picture": picture})


def _apply(ctx: SimpleNamespace, read: TurnDecision | None) -> None:
    no_lesson_for_a_picture(cast(StreamContext, ctx), Settings(), read)


@pytest.mark.parametrize("picture", ["photo", "image"])
def test_a_picture_the_read_asks_for_is_no_lesson(picture: str) -> None:
    ctx = _ctx(_PHOTO_ASK)
    assert prompt_lesson_layout(ctx.prompt_messages) == "teaching"
    _apply(ctx, _read(picture))
    assert prompt_lesson_layout(ctx.prompt_messages) is None
    system = " ".join(m["content"] for m in ctx.prompt_messages if m["role"] == "system")
    assert TEACHING_HINT not in system and "Rules." in system and "More rules." in system
    assert ctx.prompt_messages[-1] == {"role": "user", "content": _PHOTO_ASK}


@pytest.mark.parametrize("read", [None, _read("none"), _read("diagram")])
def test_a_teach_me_keeps_its_lesson_unless_the_read_says_picture(
    read: TurnDecision | None,
) -> None:
    ctx = _ctx("enséñame la ósmosis")
    _apply(ctx, read)
    assert prompt_lesson_layout(ctx.prompt_messages) == "teaching"


def test_a_lesson_beside_a_photo_keeps_its_lesson() -> None:
    """Two requests: the lesson is one of them."""
    ctx = _ctx("teach me about ancient Rome and also show me a photo of the Colosseum")
    _apply(ctx, _read("photo"))
    assert prompt_lesson_layout(ctx.prompt_messages) == "teaching"


def test_without_lesson_drops_a_note_it_empties() -> None:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": TEACH_CONTRACT},
        {"role": "user", "content": "hi"},
    ]
    assert without_lesson(messages) == [{"role": "user", "content": "hi"}]


def test_a_teach_me_after_a_disclosure_is_a_lesson() -> None:
    line = "my textbook is in english so lets do this in english. teach me osmolarity vs osmolality"
    hints = _style_format_hints(query_text=line, is_day_plan=False, minimal_personal_context=False)
    assert TEACHING_HINT in hints
    assert PERSONAL_DISCLOSURE_HINT not in hints


def test_a_disclosure_alone_keeps_its_pack() -> None:
    hints = _style_format_hints(
        query_text="my textbook is in english", is_day_plan=False, minimal_personal_context=False
    )
    assert PERSONAL_DISCLOSURE_HINT in hints
