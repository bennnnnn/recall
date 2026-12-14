"""Whether the turn asked for a practice card: a worked answer ends on the offer, never a card.

The STEM chat (2026-12-03/04) found practice cards appended to worked answers nobody asked for
practice on (p-a#2, #16, #25, #32, #77, #79, #86; m-a#17, #30, #32; m-b#37, #78, #87), most
on qwen-3.7. Each message posed a problem of its own ("A block starts from rest and slides
5.0 m down a 30° slope with μk = 0.2. Find its acceleration and its speed at the bottom."),
asked after the last reply's offer. The owner wants a worked answer to end on one line
offering a similar problem (``practice_offer``), and a card only when the learner takes it or
asks for practice.

The turn's read says that (``decision.decider_read``: practice is a problem asked for to try,
never one the message states, #2798). So a card beside a worked answer, or beside an
explanation of its own in a chat that has shown cards, stands when a lesson runs or starts (the prompt carried its contract),
a quiz is asked in the message's words, the read says practice (in any wording, a problem of
the message's own beside it included) or a yes to the offer on a message that poses no problem
of its own, a set goes on and the message is no new problem of its own, a message after the
offer that poses no problem of its own and reads as a change ("ok let me try"), or there is no
read to say (none, or a chat's first message, read against nothing): dropping a card is the
confident case only. On any other turn the reply's cards go (``quiz_check``, taken out by
``practice_sections``), with no line saying so, and the offer follows where its own rules
allow.
"""

from __future__ import annotations

from typing import Any

from app.core.aio import settled_result
from app.modules.chat.answered_window import answered_window
from app.modules.chat.lesson.lesson_layout import prompt_lesson_layout
from app.modules.chat.practice_offer_line import ends_on_practice_offer
from app.modules.chat.quiz_cards import QUIZ_LANG, last_reply_cards
from app.modules.chat.worked.card_walk import answer_cards
from app.modules.chat.worked.worked_turn import states_a_quantity
from app.modules.chat.worked.working_check import is_worked_solution
from app.modules.turn_reading.lesson_flow import active_lesson_step, outline_awaits_pick
from app.modules.turn_reading.practice import is_practice_request
from app.modules.turn_reading.school_question import is_school_exercise
from app.modules.turn_reading.turn import teaching_of
from app.modules.turn_reading.walkthrough import is_walkthrough_request
from app.services.text.md_fence_scan import without_fences

# The read's kinds, beside a yes, that take the offer: "ok let me try" reads as a change. A
# no, a thanks, a picture asked for, an answer or a question takes none.
_TAKES_THE_OFFER = frozenset({"change"})
# A practice set says one short line before its first card and one after its last
# (``QUIZ_FORMAT_HINT``); prose past this many words explains something of its own.
_PRACTICE_LINES_MAX_WORDS = 60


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
    """The reply answers something (a worked answer: its answer card, or a worked solution's
    headings; or an explanation: prose of its own around its cards) and sets practice the
    turn did not ask for. A reply that only sets a card is the read's to fix: with its card
    gone it would say nothing.

    "hey can u explain what a mole actually is, like in normal words", asked in a chat that
    had run a lesson, got a good explanation and a "Quick Check" card under it (live chat,
    2026-12-07, turn 28): the prompt asks for a card only where practice is asked or a lesson
    goes on (``practice_asked_notes``), and the model copies the chat's earlier cards. So an
    explanation loses its card only in a chat that has shown cards: only English words say a
    quiz is asked (``is_practice_request``), and "explícame qué es un mol y ponme un quiz" as a
    chat's first practice keeps its card (review of #2956)."""
    answers = works_an_answer(text) or unasked_explanation(ctx, text)
    return answers and not asked_for_practice(ctx)


def unasked_explanation(ctx: Any, text: str) -> bool:
    """The reply explains, works nothing out, in a chat that has shown cards (the docstring
    above): its cards' closing lines go with them (``practice_sections``)."""
    return not works_an_answer(text) and _explains(text) and _cards_shown_before(ctx)


def works_an_answer(text: str) -> bool:
    """The reply works an answer out: its answer card, or a worked solution's headings."""
    return is_worked_solution(text) or any(True for _ in answer_cards(text))


def _explains(text: str) -> bool:
    """Prose outside the reply's fences longer than a practice set's line before its first
    card and line after its last."""
    return len(without_fences(text, "").split()) > _PRACTICE_LINES_MAX_WORDS


def _cards_shown_before(ctx: Any) -> bool:
    """An earlier reply in the window this message answers set a practice card."""
    return any(
        getattr(row, "role", None) == "assistant"
        and isinstance(content := getattr(row, "content", None), str)
        and f"```{QUIZ_LANG}" in content
        for row in answered_window(ctx)
    )


def asked_for_practice(ctx: Any) -> bool:
    """The turn asked for a practice card (the module docstring)."""
    text = getattr(ctx, "user_message_content", None) or ""
    recent = answered_window(ctx)
    if active_lesson_step(recent) or outline_awaits_pick(recent):
        return True
    if prompt_lesson_layout(getattr(ctx, "prompt_messages", None) or []) is not None:
        # The prompt carried a lesson's contract: its card is the lesson's practice.
        return True
    if teaching_of(text) or is_walkthrough_request(text) or is_practice_request(text):
        return True
    live = getattr(ctx, "live_read", None)
    read = settled_result(live) if live is not None else None
    replies = [row for row in recent if getattr(row, "role", None) == "assistant"]
    if read is None or not replies:
        # No read, or a chat's first message, whose read reads nothing before it: nothing
        # says the card was unasked ("Solve 2x + 3 = 11, then give me one like it").
        return True
    offered = _after_the_offer(replies)
    # A set goes on (the last reply set a card): a quantity is an answer to it, no problem.
    answering = bool(last_reply_cards(recent))
    if read.follow == "practice":
        # The read's practice, but a yes to the offer it was rewritten from (``taken_offer``)
        # is never a problem of the message's own (review of #2800).
        return not (offered and poses_its_own_problem(ctx))
    if read.follow == "accept" or (offered and read.follow in _TAKES_THE_OFFER):
        # A yes to the offer, "ok let me try" read as a change included: never a problem of
        # the message's own read as one.
        return not poses_its_own_problem(ctx, answering=answering)
    if answering:
        # A set goes on: its next card stands beside an answer, never beside a new problem.
        return not poses_its_own_problem(ctx, answering=True)
    return False


def _after_the_offer(replies: list[Any]) -> bool:
    """The last reply ended on the practice offer."""
    last = getattr(replies[-1], "content", None) if replies else None
    return isinstance(last, str) and ends_on_practice_offer(last)
