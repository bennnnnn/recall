"""Assemble a partial solve from the server's replies and the unresolved sections."""

import re
from collections.abc import Sequence

from app.services.solving import PartReply
from app.services.stem.answer_fence import demote_answer_fences, mark_server_answer_fences
from app.services.text.md_fence_scan import line_fences
from app.services.worked_parts import answers_in_parts

_LABEL = re.compile(r"^\*\*\(([a-h])\)\*\*$", re.IGNORECASE)


def finish_partial_answers(text: str, parts: Sequence[PartReply]) -> str:
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line, fence in zip(text.split("\n"), line_fences(text), strict=True):
        label = _LABEL.fullmatch(line.strip()) if fence is None else None
        if label:
            current = sections.setdefault(label[1].lower(), [])
        elif current is not None:
            current.append(line)
    replies = []
    for index, part in enumerate(parts):
        if part.direct_text is not None:
            replies.append(mark_server_answer_fences(part.direct_text))
            continue
        section = "\n".join(sections.get(chr(ord("a") + index), ())).strip()
        replies.append(
            demote_answer_fences(section) if section else "This part is still unresolved."
        )
    return answers_in_parts([part.question for part in parts], replies)
