"""The question the last reply asked, for the note of a message that answers it."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.modules.chat.prompt_constants.list_reference import OPTION_PICK_MARK
from app.services.text.md_fence_scan import line_fences

# The question an answer answers: the last one the reply asked, read from its end. "To eat"
# after "Here's a random one: **Why do cats purr?** … Take a guess" got restaurants on 2 of
# 3 tries told only that it answered the last reply (2026-11-15).
_QUESTION = re.compile(r"[^\n.!?:]*\?")
_MARKUP = re.compile(r"[*_`]+")
# An emoji or a mark before the question's first word.
_LEAD = re.compile(r"^[^\w\"'(]+")
_QUESTION_TAIL = 800
_QUESTION_CHARS = 200


def _asked_question(reply: str) -> str | None:
    """The last question ``reply`` asked outside its fences (a sources card comes after it)."""
    prose = "\n".join(
        line
        for line, owner in zip(reply.split("\n"), line_fences(reply), strict=False)
        if owner is None
    )
    tail = _MARKUP.sub("", prose.rstrip()[-_QUESTION_TAIL:])
    found = [_LEAD.sub("", m.group(0)).strip() for m in _QUESTION.finditer(tail)]
    found = [q for q in found if len(q.split()) >= 2 and len(q) <= _QUESTION_CHARS]
    return found[-1] if found else None


def answered_question(
    recent: Sequence[Any] | None, messages: Sequence[dict[str, Any]]
) -> str | None:
    """The question the last reply asked, unless a pick note names another: "Is it A or B?"
    after the reply that graded it is about the lettered question before, whose note says so,
    and the last reply's "Want another round?" would point the other way."""
    last = next(
        (
            getattr(m, "content", "")
            for m in reversed(recent or [])
            if getattr(m, "role", None) == "assistant"
        ),
        "",
    )
    question = _asked_question(last) if isinstance(last, str) else None
    picks = [str(m.get("content")) for m in messages if OPTION_PICK_MARK in str(m.get("content"))]
    return question if question and all(question in pick for pick in picks) else None
