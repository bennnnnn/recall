"""A question in parts: each part's verified card under that part's own Answer heading.

One card holding every value ("v = 10 m/s; s = 25 m") under the last part's heading read
as that part's answer. When the reply answers part by part (``**Answer (a)**``,
``**Answer (b)**``) and the server solved the same parts, each heading gets its own
card, and the value lines a model wrote under it go: the card states them. A reply set out
by request (``### Image position`` … ``**Answer**``, ``### Magnification`` … ``**Answer**``)
is read the same way, each request's part matched by the working above its Answer, since
an answer in a sentence ("formed **30 cm from the lens**") states no value to match.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.services.answer_check import stated_verdict
from app.services.answer_fence import verified_answer_fence
from app.services.part.answer_cards import PART_ANSWER_HEADING as _PART_ANSWER

# A line that only restates a value: maths, "t = 2.04 s", "Answer: 2.04 s".
_RESTATED = re.compile(
    r"^\s*(?:\$[^$]+\$|\\\(.+\\\)|[A-Za-z_\\{}' ]{1,20}\s*[=≈].{0,60}|(?:\*\*)?answer\s*:.*)$",
    re.IGNORECASE,
)


# One request's own Answer heading in a reply set out by request (``### Image position`` …
# ``**Answer**``, ``prompt_constants.multi_part``): a part's, when there are two or more.
_SECTION_ANSWER = re.compile(r"^\s*(?:#{1,4}\s+)?\*\*Answer:?\*\*:?\s*$")
# Where a part's answer section ends: a rule, a heading, or the next part's Answer.
_SECTION_BREAK = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,}|#{1,4}\s|\*\*[^*]+\*\*\s*$)")


# The reply's closing "**Answer**" left with nothing under it once its card moved up.
_EMPTY_CLOSING_ANSWER = re.compile(r"\n+\s*(?:#{1,4}\s+)?\*\*Answer:?\*\*:?\s*$")


def _section_end(lines: list[str], start: int) -> int:
    """Where a part's answer lines end: the first line that is no restated value."""
    number = start
    while number < len(lines) and (not lines[number].strip() or _RESTATED.match(lines[number])):
        number += 1
    return number


def _answer_end(lines: list[str], start: int) -> int:
    """Where a part's whole answer ends, its sentences too ("The image is formed **30 cm
    from the lens**"): the next rule, heading or bold line."""
    number = start
    while number < len(lines) and not _SECTION_BREAK.match(lines[number]):
        number += 1
    return number


def _answer_regions(lines: list[str]) -> tuple[list[int], list[tuple[int, int]]]:
    """Each part's Answer heading and the lines a card is matched by: under a lettered
    heading, its answer lines; in a reply set out by request, each with a plain Answer, the
    working from the last part's answer to its own heading (feature walkthrough,
    2026-12-02). Fewer than two headings is no question in parts."""
    headings = [number for number, line in enumerate(lines) if _PART_ANSWER.match(line)]
    if len(headings) >= 2:
        return headings, [(number + 1, _section_end(lines, number + 1)) for number in headings]
    headings = [number for number, line in enumerate(lines) if _SECTION_ANSWER.match(line)]
    if len(headings) < 2:
        return [], []
    ends = [_answer_end(lines, number + 1) for number in headings]
    return headings, list(zip([0, *ends[:-1]], headings, strict=True))


def _states(lines: list[str], region: tuple[int, int], card: str) -> str:
    return stated_verdict("\n".join(lines[region[0] : region[1]]), card)


def land_one_part_card(text: str, card: str) -> str | None:
    """``text`` with the one part the server solved carded under that part's own Answer
    heading, the part whose stated value is the card's (in a reply set out by request, whose
    working ends on it, ``_answer_regions``); None unless exactly one is.

    "How long … How far …" was solved for the distance alone, and its card sat under the
    reply's closing **Answer**, below both parts, as if it answered the question
    (2026-10-29). The other parts keep the values the model wrote.
    """
    lines = text.split("\n")
    headings, regions = _answer_regions(lines)
    matching = [
        number
        for number, region in zip(headings, regions, strict=True)
        if _states(lines, region, card) in {"same", "rounded"}
    ]
    if len(matching) != 1:
        return None
    heading = matching[0]
    end = _section_end(lines, heading + 1)
    rest = "\n".join(lines[end:])
    landed = [*lines[:heading], lines[heading].strip(), "", verified_answer_fence(card)]
    joined = "\n".join(landed) + (f"\n\n{rest.lstrip(chr(10))}" if rest.strip() else "")
    return _EMPTY_CLOSING_ANSWER.sub("", joined)


def parts_conflict(text: str, cards: Sequence[str]) -> bool:
    """True when a part's own Answer lines (or, set out by request, its working) state
    another value than its card: the card would replace a worked answer with a different
    one, unseen (review, 2026-10-29)."""
    lines = text.split("\n")
    _headings, regions = _answer_regions(lines)
    lettered = any(_PART_ANSWER.match(line) for line in lines)
    if not lettered and len(regions) != len(cards):
        # Sections by request that are not the server's parts one for one ("convert 15 cm to
        # inches, then …"): a position names no part, so none is held to a card (review of
        # #2696).
        return False
    return any(
        _states(lines, region, card) == "conflict"
        for region, card in zip(regions, cards, strict=False)
    )


def land_part_cards(text: str, cards: Sequence[str]) -> str | None:
    """``text`` with each part's card under its Answer heading; None when its part answers
    are not the parts the server solved, one for one and in order: lettered (a), (b), …, or
    set out by request with each request's working ending on its card's value."""
    lines = text.split("\n")
    if len(cards) < 2:
        return None
    found = [match.group("letter") for line in lines if (match := _PART_ANSWER.match(line))]
    headings, regions = _answer_regions(lines)
    if found:
        if found != list("abcdefgh"[: len(cards)]):
            return None
    elif len(headings) != len(cards) or any(
        _states(lines, region, card) not in {"same", "rounded"}
        for region, card in zip(regions, cards, strict=True)
    ):
        return None
    out: list[str] = []
    number = 0
    while number < len(lines):
        line = lines[number]
        number += 1
        if number - 1 not in headings:
            out.append(line)
            continue
        card = cards[headings.index(number - 1)]
        number = _section_end(lines, number)
        out.extend([line.strip(), "", verified_answer_fence(card)])
        if number < len(lines):
            out.append("")
    # Each part has its card: a closing Answer heading left empty says nothing more.
    return _EMPTY_CLOSING_ANSWER.sub("", "\n".join(out))


def place_in_section(text: str, index: int, picture: str) -> str | None:
    """``text`` with ``picture`` at the end of the ``index``-th section of a reply set out by
    request, after its card and its Answer's sentence, before the rule or heading that opens
    the next (owner, 2026-11-21: each picture right after its own part; review of #2696).
    None when the reply is not set out by request or has no such section."""
    lines = text.split("\n")
    if any(_PART_ANSWER.match(line) for line in lines):
        return None
    headings = [number for number, line in enumerate(lines) if _SECTION_ANSWER.match(line)]
    if len(headings) < 2 or index >= len(headings):
        return None
    end = _answer_end(lines, headings[index] + 1)
    before = "\n".join(lines[:end]).rstrip()
    after = "\n".join(lines[end:]).lstrip("\n")
    middle = f"{before}\n\n{picture.strip()}"
    return f"{middle}\n\n{after}" if after.strip() else middle
