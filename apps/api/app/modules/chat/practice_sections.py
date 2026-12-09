# ruff: noqa: RUF001 -- the practice headings are read in the app's languages.
"""A practice card taken out of a reply with what belongs to it, and nothing else.

``practice_asked_for`` decides that a worked answer's card, or an explanation's, was not asked
for; this takes the card out. An explanation's card also takes up to two short closing lines
after it (a lesson's preview, "Want another round?"), which say nothing once it is gone; a
worked answer's line after its card is the practice offer, and stays. Its own section goes with it: a practice heading ("### Your turn", "### Práctica",
"**Your turn**") whose section holds only the card and up to two short lead-in lines above it
("Here's one to try with a 2 kg block:"). Nothing after the card goes: a line there keeps its
section. Any other heading goes only when nothing but the card is under it (an emptied "## Part
(a)"), so a "### Conclusion" keeps its sentence; a heading over only what went goes too, judged
again once it has (``### Your turn`` over "**Problem 1**" and its card). With no heading, only a lead-in ending on
a colon right above the card goes. Nothing at or above the last answer card before the card
goes, nor the practice offer; only the blank lines where something went close up.
"""

from __future__ import annotations

import re

from app.modules.chat.lesson.lesson_copy import PRACTICE_NAMES
from app.modules.chat.practice_offer_line import ends_on_practice_offer
from app.modules.chat.quiz_cards import QUIZ_LANG
from app.services.text.md_fence_scan import block_end, iter_fences, map_fence_blocks

# A heading, or a bold line standing as one ("**Your turn**").
_HEADING = re.compile(
    r"^\s{0,3}(?:#{1,6}\s+(?P<title>\S.*?)\s*#*|\*\*(?P<bold>[^*\n]{1,60})\*\*:?)\s*$"
)
# A practice heading's words in the app's languages, beyond each one's "Your turn": the
# model's own titles for the section ("Practice Problem", "Ejercicio de práctica").
_PRACTICE_TITLES = re.compile(
    r"(?:(?:practice|exercise)(?: (?:problems?|questions?|exercises?|time))?|"
    r"try (?:it|this|this one|these)(?: yourself| on your own)?|"
    r"(?:ejercicios?|preguntas?)(?: de pr[aá]ctica)?|pr[aá]ctica|"
    r"exerc[ií]cios?(?: de pr[aá]tica)?|exercices?(?: d'entra[iî]nement)?|entra[iî]nement|"
    r"упражнени[ея]|практика|alıştırma|अभ्यास|ልምምድ)\s*\d*"
)
_PRACTICE_HEAD = re.compile(r"(?:practice|exercise|try|your turn)\b")
_PRACTICE_TAIL = re.compile(r"\b(?:practice|try|try (?:it|one|this)(?: yourself)?|yourself)$")
_NOT_LETTERS = re.compile(r"[^\w\s]+")
_GONE = "\x00card-gone\x00"
# The most short lines a card's own section holds on each side of it.
_SIDE_LINES = 2
# A short line of a card's section: a lead-in or a closing line, never maths.
_SHORT_CHARS = 160
_NOT_SHORT = re.compile(r"[$=]")
# The most passes a reply's practice sections take to come out whole.
_ROUNDS = 4


def without_cards(text: str, *, closing: bool = False) -> str:
    """``text`` with every closed practice card gone (the module docstring). ``closing``: the
    reply explains, and a card's short closing lines go with it (the module docstring)."""
    marked = map_fence_blocks(text, lambda _fence, _body: _GONE, lang=QUIZ_LANG)
    if marked == text:
        return text
    lines = marked.split("\n")
    fenced = _fenced_lines(marked)
    dropped: set[int] = set()
    # Again until nothing more goes: a heading over only what went ("### Your turn" over
    # "**Problem 1**" and its card) is judged with it gone.
    for _round in range(_ROUNDS):
        seen = [_GONE if at in dropped else line for at, line in enumerate(lines)]
        found = set(dropped)
        for at, line in enumerate(seen):
            if _GONE in line:
                found.add(at)
                floor = _last_answer_card_end(marked, at)
                found |= _section_of(seen, at, floor, fenced, closing=closing)
        if found == dropped:
            break
        dropped = found
    return _closed_up(lines, dropped) + ("\n" if text.endswith("\n") else "")


def _section_of(
    lines: list[str], card: int, floor: int, fenced: set[int], *, closing: bool = False
) -> set[int]:
    """The lines around ``card`` that are its own (the module docstring); ``fenced``: the
    lines of other fences, never a lead-in or closing line. ``closing``: short closing lines
    after the card are its own too."""
    above = _short_run(lines, range(card - 1, floor, -1), fenced)
    heading_at = _next_text(lines, range((above[-1] if above else card) - 1, floor, -1))
    # Nothing after the card goes: a line there keeps its section's heading. An explanation's
    # card takes its closing lines ("Next time we'll look at molar mass.", "Want another
    # round?"), which say nothing once it is gone.
    rest = [
        at
        for at in range(card + 1, _next_heading(lines, card))
        if lines[at].strip() and _GONE not in lines[at]
    ]
    after = rest if closing and _closes(lines, rest, fenced) else []
    if after:
        rest = []
    heading = _HEADING.match(lines[heading_at]) if heading_at is not None else None
    if heading_at is not None and heading is not None and not rest:
        if _practice(heading):
            return {heading_at, *above, *after}
        if not above:
            return {heading_at, *after}  # a heading with nothing but the card under it
    # No heading of its own: only a lead-in ending on a colon right above it ("Try this:").
    return {at for at in above[:1] if lines[at].rstrip().endswith(":")} | set(after)


def _closes(lines: list[str], rest: list[int], fenced: set[int]) -> bool:
    """``rest``, the lines after a card, are only its short closing lines."""
    return 0 < len(rest) <= _SIDE_LINES and all(
        len(lines[at].strip()) <= _SHORT_CHARS
        and not _NOT_SHORT.search(lines[at])
        and not _HEADING.match(lines[at].strip())
        and at not in fenced
        for at in rest
    )


def _short_run(lines: list[str], span: range, fenced: set[int]) -> list[int]:
    """The short lines next to the card along ``span``, up to ``_SIDE_LINES``, stopping at a
    heading, a long line or maths. A lead-in is never a question; nor is any line the offer."""
    run: list[int] = []
    for at in span:
        line = lines[at].strip()
        if not line or _GONE in line:
            continue  # another card of the section goes too: step over it
        short = len(line) <= _SHORT_CHARS and not _NOT_SHORT.search(line) and at not in fenced
        offer = ends_on_practice_offer(line) or line.endswith("?")
        if _HEADING.match(line) or not short or offer or len(run) == _SIDE_LINES:
            break
        run.append(at)
    return run


def _next_text(lines: list[str], span: range) -> int | None:
    return next((at for at in span if lines[at].strip()), None)


def _next_heading(lines: list[str], card: int) -> int:
    """Where the card's section ends: the next heading, or the end."""
    return next((at for at in range(card + 1, len(lines)) if _HEADING.match(lines[at])), len(lines))


def _practice(heading: re.Match[str]) -> bool:
    """The heading names a practice section, in the app's languages."""
    title = heading["title"] or heading["bold"] or ""
    words = " ".join(_NOT_LETTERS.sub(" ", title).casefold().split())
    if words in PRACTICE_NAMES or _PRACTICE_TITLES.fullmatch(words) is not None:
        return True
    # A practice word heads or ends the title: "Practice: Kinematics", "Now you try", "Your
    # turn (practice)"; never "Application pratique" (practical).
    return bool(_PRACTICE_HEAD.match(words) or _PRACTICE_TAIL.search(words))


def _closed_up(lines: list[str], dropped: set[int]) -> str:
    """``lines`` without ``dropped``; only the blank lines around what went close up (a code
    block's blank lines elsewhere stay as written)."""
    kept: list[str] = []
    at = 0
    while at < len(lines):
        if at not in dropped and lines[at].strip():
            kept.append(lines[at])
            at += 1
            continue
        end = at
        while end < len(lines) and (end in dropped or not lines[end].strip()):
            end += 1
        if any(index in dropped for index in range(at, end)):
            if kept and end < len(lines):
                kept.append("")
        else:
            kept.extend(lines[at:end])
        at = end
    return "\n".join(kept).strip("\n")


def _fenced_lines(marked: str) -> set[int]:
    """The lines of every fence left in ``marked`` (an answer card, a code block)."""
    lines: set[int] = set()
    for fence in iter_fences(marked):
        first = marked[: fence.start].count("\n")
        last = marked[: block_end(marked, fence)].rstrip("\n").count("\n")
        lines.update(range(first, last + 1))
    return lines


def _last_answer_card_end(marked: str, card: int) -> int:
    """The line closing the last answer card above line ``card``, -1 for none: nothing up to
    it is the card's."""
    end = -1
    for fence in iter_fences(marked):
        if fence.lang != "answer" or not fence.closed:
            continue
        line = marked[: block_end(marked, fence)].rstrip("\n").count("\n")
        if line < card:
            end = max(end, line)
    return end
