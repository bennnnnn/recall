"""A question in parts: each part's verified card under that part's own Answer heading.

One card holding every value ("v = 10 m/s; s = 25 m") under the last part's heading read
as that part's answer. When the reply answers part by part (``**Answer (a)**``,
``**Answer (b)**``) and the server solved the same parts, each heading gets its own
card, and the value lines a model wrote under it go: the card states them. A reply set out
by request (``### Image position`` … ``**Answer**``, ``### Magnification`` … ``**Answer**``)
is read the same way, each request's part matched by the working above its Answer, since
an answer in a sentence ("formed **30 cm from the lens**") states no value to match.

Physics and chemistry land their one solved part this way (physics since 2026-10-29, chemistry since
the chemistry round of 2026-12-02, whose balanced equation sat under part (b)'s heading and
the mass part (b) asked had no card). A subject says how a part states its card
(``states``: chemistry reads an equation as its species and coefficients) and which lines
under the heading only say the card again (``restates``); its answer may be written under
the heading rather than worked above it (``through_answer``: "**Answer**", then the
balanced equation).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from app.services.part.answer_cards import (
    ANSWER_BOLD,
    ANSWER_CLOSE,
    ANSWER_HASHES,
    SECTION_ANSWER_HEADING,
    count_cards,
)
from app.services.part.answer_cards import PART_ANSWER_HEADING as _PART_ANSWER
from app.services.stem.answer_check import Verdict, stated_verdict
from app.services.stem.answer_fence import (
    land_answer_card,
    verified_answer_fence,
)
from app.services.stem.question_parts import PART_LETTER
from app.services.text.md_fence_scan import line_fences

# A line that only restates a value: maths, "t = 2.04 s", "Answer: 2.04 s", after its blanks
# (``restated_value``).
_RESTATED = re.compile(
    r"(?:\$[^$]+\$|\\\(.+\\\)|[A-Za-z_\\{}' ]{1,20}\s*[=≈].{0,60}|(?:\*\*)?answer\s*:.*)$",
    re.IGNORECASE,
)
# The value's name may begin in the blanks: its letters take spaces too (" = 2.04 s").
_NAMED = re.compile(r"[A-Za-z_\\{}' ]{1,20}\s*[=≈].{0,60}$", re.IGNORECASE)
# The most characters a name is.
_NAME_CHARS = 20


# Where a part's answer section ends: a rule, a heading, or the next part's Answer.
_SECTION_BREAK = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,}|#{1,4}\s|\*\*[^*]+\*\*\s*$)")


# The reply's closing "**Answer**" left with nothing under it once its card moved up.
# Read from where its run of blanks opens, keeping the blanks before its first line break: a
# search from each line break of a long run read the rest of it again (quadratic, the regex
# scan of 2026-12-14). ``_without_empty_closing_answer``.
_EMPTY_CLOSING_ANSWER = re.compile(
    rf"(?<!\s)([^\S\n]*)\n\s*{ANSWER_HASHES}{ANSWER_BOLD}{ANSWER_CLOSE}\s*$"
)


# How a part's lines relate to a card (``stated_verdict`` for a value), and whether one line
# only says the card again.
States = Callable[[str, str], Verdict]
Restates = Callable[[str], bool]


def restated_value(line: str) -> bool:
    """A line that only restates a value: maths, "t = 2.04 s", "Answer: 2.04 s".

    The line after its blanks, or a name that starts in them: in the last twenty, or one
    space before an "=" the blanks lead to. One pattern led by ``^\\s*`` backtracked over
    every blank of a long run, reading the rest of it each time (quadratic, the regex scan
    of 2026-12-14)."""
    body = len(line) - len(line.lstrip())
    if _RESTATED.match(line, body) is not None:
        return True
    space = line.rfind(" ", 0, body)
    starts = range(max(0, body - _NAME_CHARS + 1), body)
    return any(_NAMED.match(line, start) is not None for start in (*starts, space) if start >= 0)


def _section_end(lines: list[str], start: int, restates: Restates = restated_value) -> int:
    """Where a part's answer lines end: the first line that is no restated value."""
    number = start
    while number < len(lines) and (not lines[number].strip() or restates(lines[number])):
        number += 1
    return number


def _answer_end(lines: list[str], start: int) -> int:
    """Where a part's whole answer ends, its sentences too ("The image is formed **30 cm
    from the lens**"): the next rule, heading or bold line."""
    number = start
    while number < len(lines) and not _SECTION_BREAK.match(lines[number]):
        number += 1
    return number


# A bold line that states an answer ("**4 Fe + 3 O2 -> 2 Fe2O3**", "**14.3 g**"), not one
# that opens the next part ("**(b) Moles**").
_STATES_ANSWER = re.compile(r"[=→>]|\d")
_OPENS_PART = re.compile(rf"^\s*(?:#{{1,4}}\s|\*\*\s*\(?{PART_LETTER}[).])")


def _through_end(lines: list[str], start: int) -> int:
    """Where the answer written under a heading ends: its first line, even bold
    ("**4 Fe + 3 O2 -> 2 Fe2O3**"), and what follows it to the next break; at once when
    that line opens the next part or states nothing (an Answer left empty, review #2709)."""
    number = start
    while number < len(lines) and not lines[number].strip():
        number += 1
    if number >= len(lines):
        return number
    line = lines[number]
    if _SECTION_BREAK.match(line) and (
        _OPENS_PART.match(line)
        or SECTION_ANSWER_HEADING.match(line)
        or not _STATES_ANSWER.search(line)
    ):
        return start
    return _answer_end(lines, number + 1)


def _answer_regions(
    lines: list[str], *, through_answer: bool = False
) -> tuple[list[int], list[tuple[int, int]]]:
    """Each part's Answer heading and the lines a card is matched by: under a lettered
    heading, its answer lines; in a reply set out by request, each with a plain Answer, the
    working from the last part's answer to its own heading (feature walkthrough,
    2026-12-02). ``through_answer``: the lines under each heading count too, to the next
    rule, heading or bold line. Fewer than two headings is no question in parts."""
    headings = [number for number, line in enumerate(lines) if _PART_ANSWER.match(line)]
    if len(headings) >= 2:
        ends = [
            _through_end(lines, number + 1) if through_answer else _section_end(lines, number + 1)
            for number in headings
        ]
        return headings, [(number + 1, end) for number, end in zip(headings, ends, strict=True)]
    headings = [number for number, line in enumerate(lines) if SECTION_ANSWER_HEADING.match(line)]
    if len(headings) < 2:
        return [], []
    if through_answer:
        ends = [_through_end(lines, number + 1) for number in headings]
        return headings, list(zip([0, *ends[:-1]], ends, strict=True))
    ends = [_answer_end(lines, number + 1) for number in headings]
    return headings, list(zip([0, *ends[:-1]], headings, strict=True))


def _states(
    lines: list[str], region: tuple[int, int], card: str, states: States = stated_verdict
) -> str:
    said = "\n".join(lines[region[0] : region[1]])
    verdict = states(said, card)
    if verdict == "absent" and region[0] > 0 and _PART_ANSWER.match(lines[region[0] - 1]):
        # The lines under a part's own Answer heading are its answer: a bare value there
        # ("**Answer (a)**", "$350\\,\\mathrm{m/s}$") states it, as under one **Answer**
        # (STEM live QA, 2026-12-17: the wave's checked speed found no part to land under).
        return states(f"**Answer**\n\n{said}", card)
    return verdict


def _last_written(lines: list[str], heading: int) -> int | None:
    """The last line above ``heading`` that is no bold heading of its own."""
    for number in range(heading - 1, -1, -1):
        line = lines[number].strip()
        if line and not _BOLD.fullmatch(line):
            return number
    return None


def without_empty_closing_answer(text: str) -> str:
    """``text`` without a closing Answer heading left with nothing under it."""
    return _EMPTY_CLOSING_ANSWER.sub(r"\1", text)


def one_part_index(
    text: str, card: str, *, states: States = stated_verdict, through_answer: bool = False
) -> int | None:
    """Which part (0 for the first) states ``card``: the one part whose lines say its value;
    None unless exactly one does. ``through_answer``: the part whose own answer, under its
    heading, says it comes first, so a later part that quotes the equation in its working
    ("From 4 Fe + 3 O2 -> 2 Fe2O3, 4 mol of iron …") is not a second match."""
    lines = text.split("\n")
    headings, regions = _answer_regions(lines, through_answer=through_answer)

    def matching(spans: Sequence[tuple[int, int]]) -> list[int]:
        return [
            index
            for index, span in enumerate(spans)
            if _states(lines, span, card, states) in {"same", "rounded"}
        ]

    if through_answer:
        # A part states the card in its own answer, under its heading; or, its answer left
        # empty for the card, by the line its working ends on. A later part's working that
        # uses the value ("Using M = 44.01 g/mol …") states nothing (review of #2709).
        own = [(heading + 1, _through_end(lines, heading + 1)) for heading in headings]
        answered = matching(own)
        if len(answered) == 1:
            return answered[0]
        ends = [
            (last, last + 1)
            if not any(line.strip() for line in lines[top:bottom])
            and (last := _last_written(lines, heading)) is not None
            else (heading, heading)
            for heading, (top, bottom) in zip(headings, own, strict=True)
        ]
        found = matching(ends)
        return found[0] if len(found) == 1 else None
    found = matching(regions)
    return found[0] if len(found) == 1 else None


def land_one_part_card(
    text: str,
    card: str,
    *,
    states: States = stated_verdict,
    restates: Restates = restated_value,
    through_answer: bool = False,
    keep_sections: bool = False,
) -> str | None:
    """``text`` with the one part the server solved carded under that part's own Answer
    heading, the part whose stated value is the card's (in a reply set out by request, whose
    working ends on it, ``_answer_regions``); None unless exactly one is.

    "How long … How far …" was solved for the distance alone, and its card sat under the
    reply's closing **Answer**, below both parts, as if it answered the question
    (2026-10-29). The other parts keep the values the model wrote.
    """
    index = one_part_index(text, card, states=states, through_answer=through_answer)
    if index is None:
        return None
    lines = text.split("\n")
    heading = _answer_regions(lines)[0][index]
    end = _section_end(lines, heading + 1, restates)
    rest = "\n".join(lines[end:])
    landed = [*lines[:heading], lines[heading].strip(), "", verified_answer_fence(card)]
    joined = "\n".join(landed) + (f"\n\n{rest.lstrip(chr(10))}" if rest.strip() else "")
    # ``keep_sections``: the last request's own Answer stays, for its card
    # (``land_section_cards``).
    return joined if keep_sections else _EMPTY_CLOSING_ANSWER.sub(r"\1", joined)


# A line of working that states one value: "$m_{Fe_2O_3} = 14.3\\ \\text{g}$".
_BOLD = re.compile(r"\*\*[^*]+\*\*:?")
_VALUE_LINE = re.compile(
    r"^\s*\$[^$\n=]*=\s*-?\d[\d.]*(?:\s*\\times\s*10\^\{?-?\d+\}?)?"
    r"(?:\s*\\?[,;! ]?\s*\\(?:mathrm|text)\s*\{[^{}]*\}|\s*[A-Za-z/]+)?\s*\$\s*$"
)


def _carded(lines: list[str]) -> bool:
    return count_cards("\n".join(lines)) > 0


def _section_card(lines: list[str]) -> list[str]:
    """One request's section with its answer in a card, without the check: its Answer's own
    lines, or, under an Answer left empty, the value its working ends on."""
    heading = max(number for number, line in enumerate(lines) if SECTION_ANSWER_HEADING.match(line))
    under = lines[heading + 1 :]
    if _carded(under):
        return lines
    if not any(line.strip() for line in under):
        # Only the line the working ends on, right above the heading, and only a value: a
        # given or a molar mass further up is no answer (review of #2709). Else the empty
        # heading goes rather than stand alone.
        above = [
            line for line in lines[:heading] if line.strip() and not _BOLD.fullmatch(line.strip())
        ]
        if not above or not _VALUE_LINE.match(above[-1]):
            return [*lines[:heading], *under]
        lines = [*lines[: heading + 1], "", above[-1].strip()]
    return land_answer_card("\n".join(lines), None).split("\n")


def land_section_cards(text: str) -> str | None:
    """``text`` with each request's section in a reply set out by request carded, the ones
    with a card kept as they are; None when the reply is not set out by request or no
    section gained a card. "Balance …, then how many grams …" carded the balance alone, and
    the grams part asked had no card (feature walkthrough B4, 2026-12-02)."""
    lines = text.split("\n")
    if any(_PART_ANSWER.match(line) for line in lines):
        return None
    owners = line_fences(text)
    headings = [
        number
        for number, (line, owner) in enumerate(zip(lines, owners, strict=True))
        if owner is None and SECTION_ANSWER_HEADING.match(line)
    ]
    if len(headings) < 2:
        return None
    out: list[str] = []
    start = 0
    for heading in headings:
        end = _through_end(lines, heading + 1)
        out.extend(_section_card(lines[start:end]))
        start = end
    out.extend(lines[start:])
    joined = "\n".join(out)
    return joined if count_cards(joined) > count_cards(text) else None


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


def land_part_cards(text: str, cards: Sequence[str], *, stated: bool = False) -> str | None:
    """``text`` with each part's card under its Answer heading; None when its part answers
    are not the parts the server solved, one for one and in order: lettered (a), (b), …, or
    set out by request with each request's working ending on its card's value. ``stated``:
    lettered parts too must each state their card's value under their heading, for cards
    whose order is not the question's own (a card of several values, a part the plan read
    apart): "(a) What is the perimeter? (b) What is the area?" carded the area under (a)."""
    lines = text.split("\n")
    if len(cards) < 2:
        return None
    found = [match.group("letter") for line in lines if (match := _PART_ANSWER.match(line))]
    headings, regions = _answer_regions(lines)
    if found:
        if found != list("abcdefgh"[: len(cards)]):
            return None
        if stated and any(
            _states(lines, region, card) not in {"same", "rounded"}
            for region, card in zip(regions, cards, strict=True)
        ):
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
    return _EMPTY_CLOSING_ANSWER.sub(r"\1", "\n".join(out))


def place_in_section(text: str, index: int, picture: str) -> str | None:
    """``text`` with ``picture`` at the end of the ``index``-th section of a reply set out by
    request, after its card and its Answer's sentence, before the rule or heading that opens
    the next (owner, 2026-11-21: each picture right after its own part; review of #2696).
    None when the reply is not set out by request or has no such section."""
    lines = text.split("\n")
    if any(_PART_ANSWER.match(line) for line in lines):
        return None
    headings = [number for number, line in enumerate(lines) if SECTION_ANSWER_HEADING.match(line)]
    if len(headings) < 2 or index >= len(headings):
        return None
    end = _answer_end(lines, headings[index] + 1)
    before = "\n".join(lines[:end]).rstrip()
    after = "\n".join(lines[end:]).lstrip("\n")
    middle = f"{before}\n\n{picture.strip()}"
    return f"{middle}\n\n{after}" if after.strip() else middle
