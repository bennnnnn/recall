"""The turn read's extra questions for lesson cards, practice and cut-off replies."""

from __future__ import annotations

import logging
from typing import Any

from app.modules.chat.decision import decider_read
from app.modules.chat.model_routing.thinking import follows_a_cut_off_reply
from app.modules.chat.practice_open import PLAIN_WORKING, SHOWS_WORKING, shows_working_question
from app.modules.chat.quiz_cards import last_reply_cards
from app.modules.turn_reading.lesson_flow import active_lesson_step

logger = logging.getLogger(__name__)


def lesson_questions(recent: list[Any] | None) -> dict[str, dict[str, Any]] | None:
    """The questions about the last replies: their cards and lesson, the open practice problem
    (``practice_open``), and whether the message goes on with a reply cut off before its end."""
    try:
        cards = last_reply_cards(recent)
        lesson = active_lesson_step(list(recent or [])) is not None
        shown = shows_working_question(recent)  # a practice problem open: asked to see it?
    except Exception as exc:  # A read is a hint: a reply it cannot read asks nothing of it.
        logger.info("lesson questions not built (%s)", type(exc).__name__)
        return None
    questions = {**decider_read.lesson_questions(cards, lesson=lesson), **shown}
    if follows_a_cut_off_reply(recent):
        questions = {**questions, **decider_read.RESUME_QUESTION}
    return questions or None


def no_lesson_asked(lesson: dict[str, dict[str, Any]] | None) -> bool:
    """No question about a lesson or its cards: none, or only whether the message goes on with a
    cut-off reply or asks to see a practice problem worked. "how do I change a flat tire" after
    a reply that ran out of room is still asked the steps question (review of #2610)."""
    return lesson is None or set(lesson) <= {
        *decider_read.RESUME_QUESTION,
        SHOWS_WORKING,
        PLAIN_WORKING,
    }
