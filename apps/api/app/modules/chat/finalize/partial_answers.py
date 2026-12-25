"""Assemble a partial solve from the server's replies and the unresolved sections."""

import re
from collections.abc import Sequence

from app.modules.chat.simulation_fences import strip_model_drawn_fences
from app.modules.chat.turn_prep.clauses import topic_words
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

_LABEL = re.compile(
    r"^\*\*\((?P<letter>[a-t])\)(?:\s+[^*]+)?\*\*(?:\s+(?P<tail>.+))?$", re.IGNORECASE
)
_TITLED = re.compile(r"^#{2,3}\s+(?P<title>\S.*)$")
_SOLVER_DIAGRAMS = (*SERVER_DRAWN_LANGS, "arithmetic", "geometry", "graph")


def _section_heading(line: str, parts: Sequence[PartReply]) -> tuple[str, str] | None:
    if heading := _LABEL.fullmatch(line):
        return heading["letter"].lower(), heading["tail"] or ""
    if answer := PART_ANSWER_HEADING.fullmatch(line):
        return answer["letter"].lower(), "**Answer**"
    title = _TITLED.fullmatch(line)
    if title is None:
        return None
    words = title["title"].strip(" *.?:").casefold()
    matches = [i for i, part in enumerate(parts) if words and words in part.question.casefold()]
    if not matches:
        # "Average speed of the car" and "Area of the circle" reorder the question's
        # words. Keep a heading only when its subject identifies exactly one part.
        topics = topic_words(words)
        if len(topics) >= 2:
            matches = [i for i, part in enumerate(parts) if topics <= topic_words(part.question)]
    return (part_letter(matches[0]), "") if len(matches) == 1 else None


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
        heading = _section_heading(line.strip(), parts) if fence is None else None
        if heading is None:
            current.append(line)
            continue
        label, tail = heading
        # The sole pending part can begin with working before its first heading.
        leading = current if tail == "**Answer**" and not sections and pending == [label] else []
        current = sections.setdefault(label, leading)
        if tail:
            current.append(tail)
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
