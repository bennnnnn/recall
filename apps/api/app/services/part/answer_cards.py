"""Each part of an answer in its own card, under its own ``**Answer (a)**`` heading.

A reply in parts ("**Answer (a)** … **Answer (b)** …") had no card at all when the server
solved none of them: only one closing ``**Answer**`` heading is carded, so a crane's
energy and power sat on the phone as plain lines (2026-10-30). A part the server did not
verify gets the same card a one-part answer does, without the check.

One Answer heading over lettered lines ("**Answer**", "- (a) Work input = **1.2J**",
"- (b) Work output = 1.2 J", a scanned lever, 2026-11-03) answers in parts too: only (a)
went in the card and the others stayed bullets below it. Each lettered line becomes its
part's own Answer, so every part's answer is laid out alike (``answers_by_letter``).
"""

from __future__ import annotations

import re

from app.services.stem.answer_fence import ANSWER_FENCE_LANGS, answer_heading, land_answer_card
from app.services.stem.question_parts import PART_LETTER
from app.services.stem.workout import ANSWER
from app.services.text.md_fence_scan import iter_fences, line_fences

# The Answer heading's grammar, one owner: a Markdown heading's hashes when it is one, the
# bold word, a part's letter in brackets when the reply is in parts ("**Answer (a)**"), and
# a colon inside or after the bold. Each reader composes these; one that reads more or
# less of the heading says so where it reads.
ANSWER_HASHES = r"(?:#{1,4}\s+)?"
ANSWER_BOLD = rf"\*\*{ANSWER}"
ANSWER_CLOSE = r":?\*\*:?"
# "**Answer (a)**", "### **Answer (b):**": a part's Answer heading on a line of its own.
PART_ANSWER_HEADING = re.compile(
    rf"^\s*{ANSWER_HASHES}{ANSWER_BOLD} \((?P<letter>{PART_LETTER})\){ANSWER_CLOSE}\s*$"
)
# "**Answer**", "## **Answer:**": the Answer heading of no part, on a line of its own. In a
# reply set out by request (``### Image position`` … ``**Answer**``,
# ``prompt_constants.multi_part``) it is one request's own, a part's when there are two or more.
SECTION_ANSWER_HEADING = re.compile(rf"^\s*{ANSWER_HASHES}{ANSWER_BOLD}{ANSWER_CLOSE}\s*$")
_SECTION_HEADING = "**Answer**"
# "(a) …", "a) …", "**(a)** …", "- (a) …": one part's answer on a line of its own.
_LETTERED = re.compile(
    rf"^\s*(?:[-*+•]\s+)?(?:\*\*)?\(?(?P<letter>{PART_LETTER})[).](?:\*\*)?\s+(?P<value>\S.*)$"
)


# "**Answer (a):** $20.4\,\mathrm{m}$", "**Answer (a)** $8.7\,\mathrm{A}$": a part's heading
# with its value on the same line, a colon or none (live, 2026-11-21).
_HEADED_VALUE = re.compile(
    rf"^\s*(?P<head>{ANSWER_HASHES}{ANSWER_BOLD} \({PART_LETTER}\))(?::\*\*|\*\*:?)[ \t]*"
    r"(?P<value>\S.*)$"
)


def own_line_part_answers(text: str) -> str:
    """Each part's value on the line under its own Answer heading, as a heading alone reads.

    Read as no part heading, "**Answer (a):** 20.4 m" and "**Answer (b):** 4.08 s" kept their
    values and a closing card said both again, "20.4 m; 4.08 s" (2026-11-06).
    """
    lines = text.split("\n")
    owners = line_fences(text)
    out: list[str] = []
    for line, owner in zip(lines, owners, strict=True):
        match = _HEADED_VALUE.match(line) if owner is None else None
        out.extend([f"{match.group('head')}**", "", match.group("value")] if match else [line])
    return "\n".join(out)


# "**Answer (a)**", "**Answer (a):** 2.02 s": part (a)'s heading, and what follows on its line.
_FIRST_PART_HEADING = re.compile(
    rf"^(?P<lead>\s*{ANSWER_HASHES}){ANSWER_BOLD} \(a\)(?P<close>{ANSWER_CLOSE})(?P<rest>.*)$"
)


def one_answer_heading(text: str) -> str:
    """A reply with one answer under an "**Answer (a)**" and no part (b) answers one thing:
    its heading is the reply's **Answer**, and a bare **Answer** right above it goes. "**Answer**"
    then "**Answer (a)** 2.02 s" on a question asking one time and a why read as no question
    in parts, and the reply saved both headings and no card (2026-12-14)."""
    lines = text.split("\n")
    owners = line_fences(text)
    parts = [
        number
        for number, (line, owner) in enumerate(zip(lines, owners, strict=True))
        if owner is None and PART_ANSWER_HEADING.match(own_line_part_answers(line).split("\n")[0])
    ]
    if len(parts) != 1:
        return text
    found = _FIRST_PART_HEADING.match(lines[parts[0]])
    if found is None:
        return text
    # The heading alone on its line, its value under it, as a heading of no part reads.
    rest = found["rest"].strip()
    lines[parts[0] : parts[0] + 1] = [f"{found['lead']}**Answer**", *(["", rest] if rest else [])]
    above = next((n for n in range(parts[0] - 1, -1, -1) if lines[n].strip()), None)
    if above is not None and owners[above] is None and SECTION_ANSWER_HEADING.match(lines[above]):
        del lines[above : parts[0]]
    return "\n".join(lines)


def answers_by_letter(text: str) -> str:
    """``text`` with the lettered lines under its last bare Answer heading, (a), (b) and so
    on in order, each under its own ``**Answer (a)**`` heading; else ``text`` as it is."""
    lines = text.split("\n")
    prose = {number for number, owner in enumerate(line_fences(text)) if owner is None}
    headings = [number for number in sorted(prose) if answer_heading(lines[number]) == ""]
    if not headings:
        return text
    start = end = headings[-1]
    answers: list[tuple[str, str]] = []
    for number in range(start + 1, len(lines)):
        if not lines[number].strip() and number in prose:
            continue
        lettered = _LETTERED.match(lines[number]) if number in prose else None
        if lettered is None:
            break
        answers.append((lettered.group("letter"), lettered.group("value").strip()))
        end = number
    if len(answers) < 2 or [letter for letter, _ in answers] != list("abcdefgh"[: len(answers)]):
        return text
    parts = [f"**{_SECTION_HEADING[2:-2]} ({letter})**\n\n{value}" for letter, value in answers]
    return "\n".join([*lines[:start], "\n\n".join(parts), *lines[end + 1 :]])


def count_cards(text: str) -> int:
    """How many answer cards ``text`` holds."""
    return sum(fence.opener.lang in ANSWER_FENCE_LANGS for fence in iter_fences(text))


def _closing(lines: list[str], prose: list[int], last: int) -> int:
    """Where the reply's closing Answer starts after the last part, or the end. An Answer
    line directly under the last part's heading ("**Answer:** $v = 19.6$") is that part's
    own answer: a closing one follows something the part wrote (review, 2026-10-30)."""
    written = False
    for number in range(last + 1, len(lines)):
        if written and number in prose and answer_heading(lines[number]) is not None:
            return number
        written = written or bool(lines[number].strip())
    return len(lines)


def land_part_answer_cards(text: str, *, answers_only: bool = False) -> str | None:
    """``text`` with each part's final value in a card under its Answer heading; None
    unless the reply answers in two or more parts and a part gained a card.

    A part already carded stays as it is, and so does whatever follows the parts under a
    closing Answer heading ("**Answer:** It lands after 2 s.", "## Answer"): a summary,
    never one part's answer. A heading inside a code block is an example, not a part.
    ``answers_only``: as ``land_answer_card`` reads it.
    """
    text = answers_by_letter(own_line_part_answers(text))
    lines = text.split("\n")
    prose = [number for number, owner in enumerate(line_fences(text)) if owner is None]
    headings = [number for number in prose if PART_ANSWER_HEADING.match(lines[number])]
    if len(headings) < 2:
        return None
    out = lines[: headings[0]]
    closing = _closing(lines, prose, headings[-1])
    for start, end in zip(headings, [*headings[1:], closing], strict=True):
        # The part's heading read as the one Answer heading of its own section.
        section = land_answer_card(
            "\n".join([_SECTION_HEADING, *lines[start + 1 : end]]), None, answers_only=answers_only
        )
        landed = section.split("\n")
        landed[landed.index(_SECTION_HEADING)] = lines[start].strip()
        out.extend(landed)
    out.extend(lines[closing:])
    joined = "\n".join(out)
    return joined if count_cards(joined) > count_cards(text) else None
