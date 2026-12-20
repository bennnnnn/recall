"""The parts of a lesson the server asks a model for when the reply left them out.

A lesson's practice card (``LessonPractice``) and a fresh card in place of one that cannot be
shown (``fresh_practice``: it asks what the chat already asked, or every card's answer failed
its check) are written by a cheap model from the reply itself, validated with Pydantic
(CLAUDE.md golden rule 6) and laid out by the server (``lesson_shape``, ``practice_asked``,
``quiz_check``). A call that fails, times out or returns something
invalid gives None: the reply then stays as written.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.gateways.structured_completion import complete_structured
from app.models.routing_lanes import ROUTING
from app.modules.chat.prompt_constants.practice import PRACTICE_NOT_THE_EXAMPLE, QUIZ_OPTIONS_BARE
from app.modules.chat.quiz_cards import PracticeCard
from app.modules.chat.transport.stream_status import announced_if_slow

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

_REPLY_CHARS = 9000
_MESSAGE_CHARS = 600

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# Output on several lines, written as "3\\n2\\n1" or with real breaks: one line on the card.
# From where the run of blanks opens, or a written "\\n" a match's own blanks led to: a search
# from each blank of a long run read the rest of it again (quadratic, the regex scan of
# 2026-12-14).
_LINE_BREAKS = re.compile(r"(?:(?<!\s)\s*|(?<=\s))(?:\\n|\n)+\s*")


class QuizCard(BaseModel):
    """The ```quiz card the phone draws (``QuizCard.tsx``): pick an option, then check it.
    Its label is the server's (``LessonCopy.exercise``)."""

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=400)]
    code: Annotated[str, StringConstraints(max_length=1500)] = ""
    options: list[Line] = Field(min_length=3, max_length=5)
    answer: int = Field(ge=0)
    explanation: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=700)
    ]

    @field_validator("options", mode="after")
    @classmethod
    def _one_line_each(cls, options: list[str]) -> list[str]:
        return [_LINE_BREAKS.sub(", ", option) for option in options]

    @model_validator(mode="after")
    def _one_right_option(self) -> Self:
        if self.answer >= len(self.options):
            raise ValueError("answer is not an option")
        if len({option.casefold() for option in self.options}) != len(self.options):
            raise ValueError("options repeat")
        return self


class LessonPractice(BaseModel):
    topic: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    quiz: QuizCard
    # The model's read of the exchange: the learner asked to learn something and the reply
    # teaches it. "what are good first cars that dont break down a lot" was a walkthrough by
    # its words ("break down a lot"), and got "### Lesson 1: A lot" and a card asking which
    # car was recommended (maya#70, 2026-12-03).
    teaches: bool = True


_PRACTICE_SYSTEM = (
    "You write the practice card that ends a lesson. Read the lesson and write ONE "
    "multiple-choice question that checks its key idea, in the language the lesson is "
    "written in, "
    + PRACTICE_NOT_THE_EXAMPLE
    + ". If the lesson ends by asking the learner a practice question or exercise, "
    "turn that one into the card. For code, prefer 'What will this code print?' or 'What "
    "should it return?', with the code it needs in `code` (lines joined with \\n) and never "
    "repeated in the question; otherwise `code` is empty. Give 3 or 4 short options; make "
    "the wrong ones real mistakes a learner makes. "
    + QUIZ_OPTIONS_BARE
    + "`answer` is the 0-based index of the one "
    "right option; each option is one line (output on several lines as '3, 2, 1'). "
    "`explanation` says why in one or two sentences. `topic` names what the lesson teaches "
    "in 1 to 5 words, in the lesson's language. `teaches` is false when the learner asked "
    "to learn or understand nothing and the reply is no lesson (a recommendation, advice, "
    "things to buy or pick, a plan, news), else true. Plain text, no LaTeX. Return JSON: "
    '{"topic": ..., "teaches": ..., "quiz": {"question": ..., "code": ..., "options": '
    '[...], "answer": ..., "explanation": ...}}.'
)


def _messages(system: str, state: FinalizeState, reply: str) -> list[dict[str, str]]:
    asked = (state.ctx.user_message_content or "")[:_MESSAGE_CHARS]
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"THE LEARNER ASKED:\n{asked}\n\nTHE REPLY:\n{reply}"},
    ]


async def _ask[T: BaseModel](
    state: FinalizeState,
    system: str,
    schema: type[T],
    max_tokens: int,
    *,
    fixed_instructions: bool = True,
) -> T | None:
    settings = state.settings
    return await announced_if_slow(
        complete_structured(
            settings=settings,
            model_alias=ROUTING.background,
            messages=_messages(system, state, state.text[:_REPLY_CHARS]),
            schema=schema,
            max_tokens=max_tokens,
            timeout_seconds=settings.lesson_shape_timeout_seconds,
            usage=state.usage,
            allow_fallback=False,
            fallback_on_invalid=True,
            fixed_instructions=fixed_instructions,
        ),
        state.on_status,
        "composing",
        then="finishing",
    )


async def lesson_practice(state: FinalizeState) -> LessonPractice | None:
    """A practice card for the lesson in ``state.text``, or None."""
    return await _ask(state, _PRACTICE_SYSTEM, LessonPractice, 900)


_FRESH_SYSTEM = (
    "You write a new practice card in place of one that cannot be shown: it asks again what "
    "the chat already asked, or its answer did not check out. Read the reply and the card it "
    "ends on (THE CARD), and write ONE multiple-choice "
    "question on the same idea with a different example, in the reply's language. It must "
    "not ask any question in ASKED, reworded or with the same numbers. Give 3 or 4 short "
    "options with exactly one right: check each wrong option is false for the question as "
    "written. "
    + QUIZ_OPTIONS_BARE
    + "`answer` is the 0-based index of the right option; `explanation` says why in "
    "one or two sentences; `code` is empty unless the question needs code. Plain text, no "
    'LaTeX. Return JSON: {"question": ..., "code": ..., "options": [...], "answer": ..., '
    '"explanation": ...}.'
)


async def fresh_practice(
    state: FinalizeState, card: PracticeCard, asked: Sequence[str]
) -> QuizCard | None:
    """A card on ``card``'s idea that asks none of ``asked``, or None."""
    listed = "\n".join(f"- {question}" for question in asked)
    system = f"{_FRESH_SYSTEM}\n\nTHE CARD:\n{card.question}\n\nASKED:\n{listed}"
    # The card and the questions asked are this call's own: no cache mark.
    return await _ask(state, system, QuizCard, 700, fixed_instructions=False)
