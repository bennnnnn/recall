"""Which lesson layout a turn's prompt asks for, and the contract it restates beside the message.

A teach-me ("teach me Python") gets ``TEACHING_HINT``: a lesson, a whole subject's starting
at its most useful first piece. A walkthrough ("I don't understand recursion") gets ``WALKTHROUGH_HINT``:
a lesson. The style hints decide it (``prompt_format``); this module only reads their choice,
so the contract beside the message and the finalize pass that holds the reply to it
(``lesson_shape``) never disagree with the layout the prompt gave. The next lesson's contract
goes beside a message the turn's read calls an answer to a lesson (``decided_turn``), and is
read back the same way.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Literal

from app.modules.chat.prompt_constants.format import STEPS_CONTRACT, STEPS_FORMAT_HINT
from app.modules.chat.prompt_constants.lesson_flow import (
    LESSON_NEXT_OPENING,
    LESSON_RETRY_OPENING,
)
from app.modules.chat.prompt_constants.teaching import (
    LESSON_CONTRACT,
    TEACH_CONTRACT,
    TEACHING_HINT,
    WALKTHROUGH_HINT,
    programming_lesson_contract,
)
from app.modules.chat.turn_prep.reading import plan_of
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.turn_reading.teaching import teaches_only_by_showing

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

LessonLayout = Literal["teaching", "walkthrough", "next", "retry"]

_CONTRACTS: dict[LessonLayout, str] = {
    "teaching": TEACH_CONTRACT,
    "walkthrough": LESSON_CONTRACT,
    # Its contract names the lesson's number: found by its opening.
    "next": LESSON_NEXT_OPENING,
    # A wrong answer's retry: the same lesson again with a fresh card, held like "next".
    "retry": LESSON_RETRY_OPENING,
}


def lesson_layout_of(style_hints: Sequence[str]) -> LessonLayout | None:
    """The lesson layout among a turn's style hints, or None."""
    if TEACHING_HINT in style_hints:
        return "teaching"
    return "walkthrough" if WALKTHROUGH_HINT in style_hints else None


def lesson_contract(style_hints: Sequence[str]) -> list[str]:
    """The contract restated beside the user's message for the turn's lesson layout."""
    layout = lesson_layout_of(style_hints)
    return [_CONTRACTS[layout]] if layout else []


def steps_contract(style_hints: Sequence[str]) -> list[str]:
    """The steps card, restated beside a message that asks for steps in words (the read's card
    says it there itself, ``steps_turn``): only there, never on a plan or a list of tips."""
    return [STEPS_CONTRACT] if STEPS_FORMAT_HINT in style_hints else []


def prompt_lesson_layout(prompt_messages: Sequence[dict[str, Any]]) -> LessonLayout | None:
    """The lesson layout the turn's prompt carried, read from the contract beside its
    message: the finalize pass holds the reply to what the prompt asked."""
    for message in prompt_messages:
        content = message.get("content")
        if message.get("role") != "system" or not isinstance(content, str):
            continue
        for layout, contract in _CONTRACTS.items():
            if contract in content:
                return layout
    return None


# What a lesson's words put in the prompt: its layout and the contract beside the message.
_LESSON_TEXTS = (TEACHING_HINT, WALKTHROUGH_HINT, TEACH_CONTRACT, LESSON_CONTRACT)
# The pictures a message asks for in place of an answer: a photo to look up, one to paint.
_STAND_INS = frozenset({"photo", "image"})


def no_lesson_for_a_picture(
    ctx: StreamContext, settings: Settings, read: TurnDecision | None
) -> None:
    """A message whose only teach verb also means "show", which the read says asks for a
    photo or a painting and nothing else, is no lesson: "enséñame una foto de la plaza mayor
    de chinchón" got "### Lesson 1" and a quiz in place of the photo (sofia#37, 2026-12-06).
    "Teach me about volcanoes with pictures" keeps its lesson; with no read, the words
    stand."""
    if read is None or read.picture not in _STAND_INS:
        return
    if prompt_lesson_layout(ctx.prompt_messages) not in ("teaching", "walkthrough"):
        return
    text = ctx.user_message_content or ""
    if not teaches_only_by_showing(text) or plan_of(text, settings).multi:
        return  # "teach me about Rome and show me the Colosseum": the lesson is a part
    note_prompt_rule("read.no_lesson")
    ctx.prompt_messages = without_lesson(ctx.prompt_messages, text)


def without_lesson(messages: list[dict[str, Any]], query: str = "") -> list[dict[str, Any]]:
    """The prompt without a lesson's layout and contracts (a programming lesson's for
    ``query`` too); a note left empty goes."""
    texts = [*_LESSON_TEXTS, programming_lesson_contract(query)]
    out: list[dict[str, Any]] = []
    for message in messages:
        content = message.get("content")
        if message.get("role") == "system" and isinstance(content, str):
            changed = content
            for text in filter(None, texts):
                changed = changed.replace(text, "")
            if changed != content:
                changed = re.sub(r"\n{3,}", "\n\n", changed).strip()
                if not changed:
                    continue
                message = {**message, "content": changed}
        out.append(message)
    return out
