"""The turn read's extra questions for lesson cards, practice and cut-off replies."""

from __future__ import annotations

import logging
from typing import Any

from app.modules.chat.decision import decider_read, picture_read
from app.modules.chat.model_routing.thinking import follows_a_cut_off_reply
from app.modules.chat.practice_open import PLAIN_WORKING, SHOWS_WORKING, shows_working_question
from app.modules.chat.quiz_cards import last_reply_cards
from app.modules.chat.reply_language import plain_language
from app.modules.turn_reading.lesson_flow import active_lesson_step
from app.services.subjects.registry import counting_problem

logger = logging.getLogger(__name__)


def lesson_questions(recent: list[Any] | None, line: str = "") -> dict[str, dict[str, Any]] | None:
    """The questions about the last replies: their cards and lesson, the open practice problem
    (``practice_open``), and whether the message goes on with a reply cut off before its end."""
    # The counting and fraction cards are written in English: a line in another language gets
    # the picture it asks for instead.
    if plain_language(line) not in (None, "en"):
        line = ""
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
    if not questions and (problem := counting_problem(picture_read.raw_turns(recent), line)):
        questions["counting"] = {
            "type": "choice",
            "instructions": (
                f"Check the candidate {problem} against the whole request. If counts change "
                "in prose, accept only an explicit continuation with the same objects, "
                "operation and operand roles. Reject ambiguous changes, another operation "
                "or a different order. For division the total comes first and group count "
                "second. For multiplication it is rows then items per row. Choose other "
                "on any mismatch. What should happen to the counting "
                "demonstration for that calculation? A correction about the medium or source "
                "of its visual means show it here using the app's own objects to count. "
                "Choose other if any quantities describe a "
                "different task instead of illustrating this same calculation."
            ),
            "criteria": {
                "other": "a plain calculation, unrelated or different intent, an answer, "
                "practice, a specific written method, multiple tasks, "
                "a separate picture or art request, acknowledgement or changing topic",
                "hint": "a clue or a starting step for this calculation, withholding the answer",
                "show": "explain how the result follows, demonstrate, replay, draw or animate "
                "that calculation, accept a demonstration, correct its presentation or "
                "reject external pictures in favour of a native demonstration, help a learner "
                "who is still confused or needs a simpler explanation, or let them count the "
                "objects themselves",
            },
        }
    return questions or None


def no_lesson_asked(lesson: dict[str, dict[str, Any]] | None) -> bool:
    """No question about a lesson or its cards: none, or only whether the message goes on with a
    cut-off reply or asks to see a practice problem worked. "how do I change a flat tire" after
    a reply that ran out of room is still asked the steps question (review of #2610)."""
    return lesson is None or set(lesson) <= {
        "counting",
        *decider_read.RESUME_QUESTION,
        SHOWS_WORKING,
        PLAIN_WORKING,
    }
