"""A lesson's card answered wrong, as the server graded it: the lesson again with a fresh card.

The retry contract (``lesson_flow.lesson_retry_contract``) asks the reply to say "Not quite",
give the fix, then repeat the lesson's title and set one new card on the same idea. Prompts do
not hold: in the live chat (2026-12-08 and 2026-12-09) both wrong answers to a lesson's card,
"B" to a factoring card and "A" to a difference of squares, got the fix and nothing after it,
so the lesson stopped with no card to try again and the next message read no lesson.

So the server holds it, on the turn whose prompt carried the retry contract for an answer the
server graded wrong (never the judge's contract, where the reply decides and a right answer
goes on to the next lesson): a reply with no lesson title and no card gets a fresh card on
that card's idea that asks nothing the chat asked (``lesson_calls.fresh_practice``, held to
``practice_asked.repeats_asked`` as every fresh card is) under the
lesson's practice heading (the reply's own, or one in the lesson's language), with the
lesson's own title line, from the reply whose card was answered, right above that heading.
A call that fails leaves the reply as written.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.modules.chat.answered_window import answered_window
from app.modules.chat.lesson.lesson_calls import QuizCard, fresh_practice
from app.modules.chat.lesson.lesson_copy import LessonCopy, lesson_copy, titled_copy
from app.modules.chat.practice_asked import listed_cards, repeats_asked
from app.modules.chat.prompt_constants.lesson_flow import LESSON_RETRY_OPENING
from app.modules.chat.quiz_cards import QUIZ_LANG, last_reply_cards
from app.modules.turn_reading.lesson_flow import has_lesson_title, lesson_titles
from app.services.text.md_fence_scan import iter_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

# The retry contract's own words: the server graded the answer wrong. The judge's contract
# opens the same way but says "is graded as the note" or "is none of its options".
_GRADED_WRONG = re.compile(re.escape(LESSON_RETRY_OPENING) + r"(\d{1,2}) is wrong\.")


def graded_wrong(prompt_messages: Sequence[dict[str, Any]]) -> int | None:
    """The lesson whose card the server graded the answer to wrong, from the contract beside
    the message, or None."""
    for message in prompt_messages:
        content = message.get("content")
        if message.get("role") == "system" and isinstance(content, str):
            if found := _GRADED_WRONG.search(content):
                return int(found.group(1))
    return None


async def retry_parts(
    state: FinalizeState, text: str, locale: str | None
) -> tuple[str, QuizCard, LessonCopy] | None:
    """The answered lesson's own title line, a fresh card and the lesson's words (its
    title's language, never the one-letter answer's) for a reply to a wrong answer that left the title
    and card out (the module docstring), or None; ``lesson_shape`` places them."""
    number = graded_wrong(state.ctx.prompt_messages)
    if number is None or has_lesson_title(text):
        return None
    if any(fence.lang == QUIZ_LANG for fence in iter_fences(text)):
        return None
    recent = answered_window(state.ctx)
    cards = last_reply_cards(recent)
    last = _last_reply(recent) or ""
    titles = [
        line.strip()
        for line in last.splitlines()
        if any(step == number for step, _topic in lesson_titles(line))
    ]
    if not cards or not titles:
        return None
    # The chat's whole card list, as the other fresh cards get, and never one that asks again
    # a listed card or the problem this fix just worked out (review of #2963).
    listed = [*listed_cards(state), cards[-1].text]
    quiz = await fresh_practice(state, cards[-1], listed)
    if quiz is not None and repeats_asked(state, quiz, listed):
        return None
    # The lesson's words in its title's language, else the fix's: never the one-letter
    # answer's, and a fix of one word and some maths names none (review of #2963).
    words = titled_copy(titles[-1]) or lesson_copy(text, locale)
    return None if quiz is None else (titles[-1], quiz, words)


def _last_reply(recent: Sequence[Any]) -> str | None:
    for message in reversed(recent):
        if getattr(message, "role", None) == "assistant":
            content = getattr(message, "content", None)
            return content if isinstance(content, str) else None
    return None
