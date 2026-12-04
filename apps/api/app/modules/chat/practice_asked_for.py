"""Whether the turn asked for a practice card: a worked answer ends on the offer, never a card.

The STEM chat (2026-12-03/04) found practice cards appended to worked answers nobody asked for
practice on (p-a#2, #16, #25, #32, #77, #79, #86; m-a#17, #30, #32; m-b#37, #78, #87), most
on qwen-3.7. Each message posed a problem of its own ("A block starts from rest and slides
5.0 m down a 30° slope with μk = 0.2. Find its acceleration and its speed at the bottom."),
asked after the last reply's offer, and the read took it for a yes to that offer. The owner
wants a worked answer to end on one line offering a similar problem (``practice_offer``), and
a card only when the learner takes it or asks for practice.

So a card stands beside a worked answer only on a turn that asked for one: a lesson running or starting, a quiz or
practice asked in the message's words, or, on a message that poses no problem of its own (the
server solved none in it, it reads as no school exercise and states no quantity), the read's yes to practice, a
set going on (the last reply set a card) or no read to say. On any other turn the reply's
cards go (``quiz_check.hold_quiz_cards``), with no line saying so,
and the offer is said instead.
"""

from __future__ import annotations

import re
from typing import Any

from app.core.aio import settled_result
from app.modules.chat.lesson.lesson_copy import PRACTICE_NAMES
from app.modules.chat.quiz_cards import QUIZ_LANG, last_reply_cards
from app.modules.chat.worked.card_walk import answer_cards
from app.modules.chat.worked.worked_turn import states_a_quantity
from app.modules.chat.worked.working_check import is_worked_solution
from app.modules.turn_reading.lesson_flow import active_lesson_step, outline_awaits_pick
from app.modules.turn_reading.practice import is_practice_request
from app.modules.turn_reading.school_question import is_school_exercise
from app.modules.turn_reading.turn import teaching_of
from app.modules.turn_reading.walkthrough import is_walkthrough_request
from app.services.text.md_fence_scan import block_end, iter_fences, map_fence_blocks

# The read's kinds that take practice: a request for a similar problem, a yes to an offer.
_TAKES_PRACTICE = frozenset({"practice", "accept"})


def poses_its_own_problem(ctx: Any, *, answering: bool = False) -> bool:
    """The message is a problem of its own: the server solved one in it, it reads as a school
    exercise, or it states a quantity to work with ("1.25 m", "30 N"). ``answering``: a set
    is under way, where a quantity is an answer to its card ("for the exercise i get 5.18
    m/s²"), never a problem of its own."""
    text = getattr(ctx, "user_message_content", None) or ""
    if getattr(ctx, "verified_subject", None) is not None:
        return True
    return is_school_exercise(text) or (not answering and states_a_quantity(text))


def unasked_cards(ctx: Any, text: str) -> bool:
    """The reply works an answer out (its answer card, or a worked solution's headings) and
    sets practice the turn did not ask
    for. A reply that only sets a card, the read having taken a new question for practice,
    is the read's to fix: with its card gone it would say nothing."""
    worked = is_worked_solution(text) or any(True for _ in answer_cards(text))
    return worked and not asked_for_practice(ctx)


def asked_for_practice(ctx: Any) -> bool:
    """The turn asked for a practice card (the module docstring)."""
    text = getattr(ctx, "user_message_content", None) or ""
    recent = _answered_window(ctx)
    if active_lesson_step(recent) or outline_awaits_pick(recent):
        return True
    if teaching_of(text) or is_walkthrough_request(text) or is_practice_request(text):
        return True
    if _PROBLEM_TO_PRACTISE.search(text):
        return True  # "Solve 2x + 3 = 11, then give me a practice problem like it"
    live = getattr(ctx, "live_read", None)
    read = settled_result(live) if live is not None else None
    # A set under way (the last reply set a card) or no read to say: any message but a new
    # problem of its own may get the next card.
    answering = bool(last_reply_cards(recent))
    if read is not None and read.follow not in _TAKES_PRACTICE and not answering:
        return False
    return not poses_its_own_problem(ctx, answering=answering)


def _answered_window(ctx: Any) -> list[Any]:
    """The chat's rows the message answers: a regenerate's window without the reply it redoes."""
    backup = getattr(ctx, "regenerate_backup", None)
    redoing = getattr(backup, "message_id", None)
    rows = list(getattr(ctx, "recent_messages", None) or [])
    return [row for row in rows if redoing is None or getattr(row, "id", None) != redoing]


# A problem asked for to practise on, beside a problem of the message's own: "a practice
# problem like it", "a similar question to try", "one to practice" (review of #2785).
_PROBLEM_TO_PRACTISE = re.compile(
    r"\b(?:practice|similar)\s+(?:problems?|questions?|exercises?|ones?)\b|"
    r"\b(?:one|some|another)\s+(?:more\s+)?(?:to|for\s+me\s+to)\s+practi[cs]e\b",
    re.IGNORECASE,
)
# A heading, or a bold line standing as one ("**Your turn**").
_HEADING = re.compile(
    r"^\s{0,3}(?:#{1,6}\s+(?P<title>\S.*?)\s*#*|\*\*(?P<bold>[^*\n]{1,60})\*\*:?)\s*$"
)
# A practice heading's words beyond the app's own "Your turn": "Practice Problem", "Try it".
_PRACTICE_WORDS = re.compile(r"\b(?:practice|try|exercise)\b", re.IGNORECASE)
_NOT_LETTERS = re.compile(r"[^\w\s]+")
_GONE = "\x00card-gone\x00"
# The most lead-in lines a card's own section holds.
_LEAD_INS = 2
# A lead-in to a card: one short line of words ("Here's one to try on your own."), never a
# question (the offer ends on one) nor a line with numbers or maths.
_LEAD_IN_CHARS = 120
_NO_LEAD_IN = re.compile(r"[\d$=?]")


def without_cards(text: str) -> str:
    """``text`` with every closed practice card gone, and with it only what belongs to the
    card: a practice heading ("### Your turn", "### Tu turno") whose section holds only the
    card and up to two short lead-in lines ("Here's one to try."), and those lines; any other
    heading with nothing but the card under it; or a lead-in ending on a colon right above it.
    Nothing at or above the last answer card before the card goes, nor any question (the
    offer)."""
    marked = map_fence_blocks(text, lambda _fence, _body: _GONE, lang=QUIZ_LANG)
    if marked == text:
        return text
    lines = marked.split("\n")
    dropped: set[int] = set()
    for at, line in enumerate(lines):
        if _GONE in line:
            dropped.add(at)
            dropped |= _belongs_to_card(lines, at, _last_answer_card_end(marked, at))
    return _closed_up(lines, dropped) + ("\n" if text.endswith("\n") else "")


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


def _belongs_to_card(lines: list[str], card: int, floor: int) -> set[int]:
    """The lines above ``card`` that are its own (``without_cards``)."""
    leads: list[int] = []
    at = card - 1
    while at > floor:
        line = lines[at]
        if not line.strip():
            at -= 1
            continue
        heading = _HEADING.match(line)
        if heading is not None:
            # A practice heading ("Your turn" in the app's languages) goes with its lead-ins;
            # any other ("### Conclusion" over its sentence) only when nothing but the card is
            # under it (review of #2785).
            if _practice(heading) or not leads:
                return {at, *leads} if _section_ends(lines, card) else set()
            break
        if len(leads) == _LEAD_INS or not _lead_in(line):
            break
        leads.append(at)
        at -= 1
    # No heading over the card: a lead-in goes only when it ends on a colon ("Try this:").
    return {lead for lead in leads if lines[lead].rstrip().endswith(":")}


def _practice(heading: re.Match[str]) -> bool:
    """The heading names a practice section: "Your turn" in the app's languages, or a practice
    or try ("### Practice Problem", "### Your Turn!", "**Your turn**")."""
    title = heading["title"] or heading["bold"] or ""
    words = " ".join(_NOT_LETTERS.sub(" ", title).casefold().split())
    return words in PRACTICE_NAMES or bool(_PRACTICE_WORDS.search(words))


def _lead_in(line: str) -> bool:
    words = line.strip()
    return len(words) <= _LEAD_IN_CHARS and not _NO_LEAD_IN.search(words)


def _section_ends(lines: list[str], card: int) -> bool:
    """Nothing but blank lines follows the card before the next heading or the end."""
    for line in lines[card + 1 :]:
        if _HEADING.match(line):
            return True
        if line.strip() and _GONE not in line:
            return False
    return True
