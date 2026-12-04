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
from app.modules.chat.quiz_cards import QUIZ_LANG, last_reply_cards
from app.modules.chat.worked.card_walk import answer_cards
from app.modules.chat.worked.worked_turn import states_a_quantity
from app.modules.chat.worked.working_check import is_worked_solution
from app.modules.turn_reading.lesson_flow import active_lesson_step, outline_awaits_pick
from app.modules.turn_reading.practice import is_practice_request
from app.modules.turn_reading.school_question import is_school_exercise
from app.modules.turn_reading.turn import teaching_of
from app.modules.turn_reading.walkthrough import is_walkthrough_request
from app.services.text.md_fence_scan import map_fence_blocks

# The read's kinds that take practice: a request for a similar problem, a yes to an offer.
_TAKES_PRACTICE = frozenset({"practice", "accept"})


def poses_its_own_problem(ctx: Any) -> bool:
    """The message is a problem of its own: the server solved one in it, it reads as a school
    exercise, or it states a quantity to work with ("1.25 m", "30 N")."""
    text = getattr(ctx, "user_message_content", None) or ""
    if getattr(ctx, "verified_subject", None) is not None:
        return True
    return is_school_exercise(text) or states_a_quantity(text)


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
    recent = list(getattr(ctx, "recent_messages", None) or [])
    if active_lesson_step(recent) or outline_awaits_pick(recent):
        return True
    if teaching_of(text) or is_walkthrough_request(text) or is_practice_request(text):
        return True
    live = getattr(ctx, "live_read", None)
    read = settled_result(live) if live is not None else None
    # A set under way (the last reply set a card) or no read to say: any message but a new
    # problem of its own may get the next card.
    if read is not None and read.follow not in _TAKES_PRACTICE and not last_reply_cards(recent):
        return False
    return not poses_its_own_problem(ctx)


_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(?P<title>\S.*?)\s*#*\s*$")
_GONE = "\x00card-gone\x00"
# The practice section's heading the app's contracts ask for ("### Your turn").
_YOUR_TURN = "your turn"
# A lead-in to a card: one short line of words ("Here's one to try on your own."), never a
# question (the offer ends on one) nor a line with numbers or maths.
_LEAD_IN_CHARS = 120
_NO_LEAD_IN = re.compile(r"[\d$=?]")
_ANSWER_CARD = re.compile(r"^\s*```answer\b")
_FENCE_CLOSE = re.compile(r"^\s*```\s*$")


def without_cards(text: str) -> str:
    """``text`` with every closed practice card gone, and with it only what belongs to the
    card: a "Your turn" heading over it, a heading with nothing but the card under it, and a
    lead-in line between that heading and the card, or one ending on a colon right above
    it. Nothing at or above the last answer card goes, nor any question (the offer)."""
    marked = map_fence_blocks(text, lambda _fence, _body: _GONE, lang=QUIZ_LANG)
    if marked == text:
        return text
    lines = marked.split("\n")
    floor = _last_answer_card_end(lines)
    dropped: set[int] = set()
    for at, line in enumerate(lines):
        if _GONE in line:
            dropped.add(at)
            dropped |= _belongs_to_card(lines, at, floor)
    kept = [line for at, line in enumerate(lines) if at not in dropped]
    tidy = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip("\n")
    return tidy + ("\n" if text.endswith("\n") else "")


def _last_answer_card_end(lines: list[str]) -> int:
    """The line closing the last answer card, -1 for none: nothing up to it is the card's."""
    end, inside = -1, False
    for at, line in enumerate(lines):
        if _ANSWER_CARD.match(line):
            inside = True
        elif inside and _FENCE_CLOSE.match(line):
            end, inside = at, False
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
            if heading["title"].strip("*_ ").casefold() == _YOUR_TURN:
                return {at, *leads}
            return {at} if not leads and _section_ends(lines, card) else set()
        if len(leads) == 1 or not _lead_in(line):
            break
        leads.append(at)
        at -= 1
    # No heading over the card: a lead-in goes only when it ends on a colon ("Try this:").
    return {lead for lead in leads if lines[lead].rstrip().endswith(":")}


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
