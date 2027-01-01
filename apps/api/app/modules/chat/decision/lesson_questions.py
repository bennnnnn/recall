"""The turn read's extra questions for lesson cards, practice and cut-off replies."""

from __future__ import annotations

import logging
from typing import Any

from app.modules.chat.decision import decider_read, picture_read
from app.modules.chat.model_routing.thinking import follows_a_cut_off_reply
from app.modules.chat.practice_open import PLAIN_WORKING, SHOWS_WORKING, shows_working_question
from app.modules.chat.quiz_cards import last_reply_cards
from app.modules.turn_reading.lesson_flow import active_lesson_step
from app.services.subjects.registry import counting_problem, fraction_pair

logger = logging.getLogger(__name__)


def lesson_questions(recent: list[Any] | None, line: str = "") -> dict[str, dict[str, Any]] | None:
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
                "of its visual means show it here using the app's own moving objects. "
                "If the learner wants to control each step, choose try even when they "
                "also ask for an explanation. Choose other if any quantities describe a "
                "different task instead of illustrating this same calculation."
            ),
            "criteria": {
                "other": "a plain calculation, unrelated or different intent, an answer, "
                "practice, a specific written method, multiple tasks, "
                "a separate picture or art request, acknowledgement or changing topic",
                "hint": "a clue or a starting step for this calculation, withholding the answer",
                "show": "explain how the result follows, demonstrate, replay, draw or animate "
                "that calculation, accept a demonstration, correct its presentation or "
                "reject external pictures in favour of a native demonstration",
                "try": "the learner is still confused, needs a simpler explanation, or wants "
                "to try counting the objects interactively",
            },
        }
    if not questions and fraction_pair(line):
        questions["fraction_view"] = {
            "type": "choice",
            "instructions": (
                "Is the entire request for a visual explanation of two fractions of one whole? "
                "Use a bar only if it answers the complete question."
            ),
            "criteria": {
                "other": "a different task, plain calculation, hint, learner answer, addition, "
                "subtraction, division, different wholes, a specific method, or multiple tasks",
                "compare": "show which fraction is bigger or smaller, or illustrate equivalence",
                "multiply": "show a fraction of another fraction, or illustrate their product",
            },
        }
    return questions or None


def no_lesson_asked(lesson: dict[str, dict[str, Any]] | None) -> bool:
    """No question about a lesson or its cards: none, or only whether the message goes on with a
    cut-off reply or asks to see a practice problem worked. "how do I change a flat tire" after
    a reply that ran out of room is still asked the steps question (review of #2610)."""
    return lesson is None or set(lesson) <= {
        "counting",
        "fraction_view",
        *decider_read.RESUME_QUESTION,
        SHOWS_WORKING,
        PLAIN_WORKING,
    }
