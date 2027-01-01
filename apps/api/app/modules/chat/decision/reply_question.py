"""Identify the last complete question in a reply without using fenced content."""

import re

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


def asked_question(reply: str) -> str | None:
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
