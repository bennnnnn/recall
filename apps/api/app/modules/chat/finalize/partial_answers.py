"""Assemble a partial solve from the server's replies and the unresolved sections."""

import re
from collections.abc import Sequence

from app.modules.chat.simulation_fences import strip_model_drawn_fences
from app.services.part.answer_cards import PART_ANSWER_HEADING, own_line_part_answers
from app.services.solving import PartReply
from app.services.stem.answer_fence import (
    ANSWER_FENCE_LANGS,
    SERVER_DRAWN_LANGS,
    UNCHECKED_ANSWER_MARKER,
    VERIFIED_ANSWER_MARKER,
    answer_header_and_value,
    land_answer_card,
    mark_server_answer_fences,
)
from app.services.text.md_fence_scan import line_fences, map_closed_fences
from app.services.worked_parts import answers_in_parts, part_letter

_LABEL = re.compile(r"^\*\*\((?P<letter>[a-h])\)(?:\s+[^*]+)?\*\*$", re.IGNORECASE)
_TITLED = re.compile(r"^#{2,3}\s+(?P<title>\S.*)$")
_SOLVER_DIAGRAMS = (*SERVER_DRAWN_LANGS, "arithmetic", "geometry", "graph")


def _section_letter(line: str, parts: Sequence[PartReply]) -> str | None:
    heading = _LABEL.fullmatch(line) or PART_ANSWER_HEADING.fullmatch(line)
    if heading is not None:
        return heading["letter"].lower()
    title = _TITLED.fullmatch(line)
    if title is None:
        return None
    words = title["title"].strip(" *.?:").casefold()
    matches = [
        chr(ord("a") + index)
        for index, part in enumerate(parts)
        if words and words in part.question.casefold()
    ]
    return matches[0] if len(matches) == 1 else None


def _unchecked_card(body: str) -> str:
    headers, value = answer_header_and_value(body)
    if not value:
        return ""
    rest = [
        line for line in headers if line not in {VERIFIED_ANSWER_MARKER, UNCHECKED_ANSWER_MARKER}
    ]
    return "\n".join(["```answer", UNCHECKED_ANSWER_MARKER, *rest, value, "```", ""])


def finish_partial_answers(text: str, parts: Sequence[PartReply]) -> str:
    text = own_line_part_answers(text)
    pending = [part_letter(index) for index, part in enumerate(parts) if part.direct_text is None]
    sections: dict[str, list[str]] = {}
    current: list[str] = []
    for line, fence in zip(text.split("\n"), line_fences(text), strict=True):
        label = _section_letter(line.strip(), parts) if fence is None else None
        if label is None:
            current.append(line)
            continue
        is_answer = PART_ANSWER_HEADING.fullmatch(line) is not None
        # The sole pending part can begin with working before its first heading.
        leading = current if is_answer and not sections and pending == [label] else []
        current = sections.setdefault(label, leading)
        if is_answer:
            current.append("**Answer**")
    replies = []
    for index, part in enumerate(parts):
        if part.direct_text is not None:
            replies.append(mark_server_answer_fences(part.direct_text))
            continue
        section = "\n".join(sections.get(part_letter(index), ())).strip()
        if not sections and len(pending) == 1:
            section = text.strip()
        section = strip_model_drawn_fences(section, _SOLVER_DIAGRAMS)
        for lang in ANSWER_FENCE_LANGS:
            section = map_closed_fences(section, lang, _unchecked_card)
        section = land_answer_card(section, None, school=True)
        replies.append(section.strip() or "This part is still unresolved.")
    return answers_in_parts([part.question for part in parts], replies)
