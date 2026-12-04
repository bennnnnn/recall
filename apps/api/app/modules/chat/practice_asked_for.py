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


_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+\S")
_GONE = "\x00card-gone\x00"
# A section's lead-in to its card: one short line of words ("Here's one to try on your own.").
_LEAD_IN_CHARS = 120
_NO_LEAD_IN = re.compile(r"[\d$=]")


def without_cards(text: str) -> str:
    """``text`` with every closed practice card gone, and with it its section's heading and
    lead-in when the section holds nothing else ("### Your turn", "Here's one to try.")."""
    marked = map_fence_blocks(text, lambda _fence, _body: _GONE, lang=QUIZ_LANG)
    if marked == text:
        return text
    sections: list[list[str]] = [[]]
    for line in marked.split("\n"):
        if _HEADING.match(line):
            sections.append([])
        sections[-1].append(line)
    kept: list[str] = []
    for section in sections:
        if any(_GONE in line for line in section):
            rest = [line for line in section if _GONE not in line]
            body = [line for line in rest if line.strip() and not _HEADING.match(line)]
            headed = bool(rest) and _HEADING.match(rest[0]) is not None
            if all(_lead_in(line) for line in body):
                rest = [] if headed else [line for line in rest if not line.strip()]
            section = rest
        kept.extend(section)
    tidy = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip("\n")
    return tidy + ("\n" if text.endswith("\n") else "")


def _lead_in(line: str) -> bool:
    words = line.strip()
    return len(words) <= _LEAD_IN_CHARS and not _NO_LEAD_IN.search(words)
