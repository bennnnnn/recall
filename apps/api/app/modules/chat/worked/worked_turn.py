"""Which turns ask the model for a ```worked block: a calculation no solver checked.

A turn qualifies when nothing verified answers it (no solve, no instant reply, no money
card), it is no small talk, lesson or message of several requests, its message holds a
number, and the readers say it is a question to work: its subject is maths, physics or
chemistry (the subject order, ``services/subjects/order.py``; not when only a word named
it, "remind me to study chemistry at 7pm"), or it is a school exercise or a science question
that states a quantity (``turn_reading.school_question``, ``question_kinds``). The model
still answers in prose a question that asks no calculation, a yes or no on a figure the chat
already worked out, and a young child's homework (plain steps, the answer in bold); the
contract says so.

Physics lays the block out as its verified replies are laid out (``WorkedLayout``).

A message that only states the student's own results and asks whether they are right ("My
answers: 1) 1 mol 2) 110 g. Did I get them right?") asks for no new value: it gets no block,
and the reply compares each result with the right one (``RESULT_CHECK_CONTRACT``). A new
question beside a claim ("How many grams in 0.5 mol NaCl? I got 29.2 g, am I right?") keeps
its block, for the question.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, get_args

from app.core.config import Settings
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt.prompt_subjects import SUBJECT_HINTS
from app.modules.chat.prompt_constants.multi_part import question_in_parts_note
from app.modules.chat.prompt_constants.worked import (
    ANSWER_ONLY_NOTE,
    RESULT_CHECK_CONTRACT,
    WORKED_BLOCK_CONTRACT,
    WORKED_COLUMN_VECTORS_NOTE,
    WORKED_PARTS_NOTE,
    worked_parts_note,
)
from app.modules.chat.turn_prep.worksheet import one_problem_questions
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.turn_reading.question_kinds import is_science_question
from app.modules.turn_reading.school_question import is_school_exercise
from app.modules.turn_reading.turn import current_turn_reading, teaching_of
from app.modules.turn_reading.vector_notation import writes_column_vectors
from app.services.solving import SubjectName
from app.services.stem.question_form import asks_answer_only
from app.services.stem.question_parts import labelled_part_texts
from app.services.stem.rounding_rule import rounding_asked
from app.services.stem.student_claim import only_checks_stated_results

# Every registered subject's line is a calculation's when it states one.
_STEM_SUBJECTS: frozenset[str] = frozenset(get_args(SubjectName))
# Subject-order steps that read a subject from a word, not from a problem's shape.
_WORD_CUE_REASONS = frozenset({"chemistry_question"})
# A number with a unit after it ("100 meters", "4 g", "30°", "5 кг", "5 किलो"); a digit
# inside a formula (CO2) or a time (10am) is none, nor a bare percent ("100% yes" is an
# answer, not a problem). The unit is "°" or a run of letters in any script: "30°" stated
# nothing (its "\b" never matched after "°"), and a Russian, Amharic or Hindi question
# stated none at all, so a question no reader claimed got no working (physics round, and
# Codex's Amharic turns, 2026-12-18).
_QUANTITY = re.compile(
    r"(?<![^\W\d_]|[\d.])\d+(?:[.,]\d+)?\s?(?!am\b|pm\b)"
    r"(?:°[CFKcfk]?(?![^\W\d_])|[^\W\d_]{1,12}(?![^\W\d_]))"
)


def worked_layout(
    content: str,
    subject: str | None,
    settings: Settings,
    *,
    answered: bool,
    lightweight: bool,
    several_requests: bool,
) -> WorkedLayout | None:
    """The layout of this turn's ```worked block, or None when the turn gets none.

    ``answered``: a verified solve, an instant reply or a money card answers the turn. The
    questions of one problem a message asks without lettering them are its parts as lettered
    ones would be (``TurnPlan.questions``).
    """
    if not settings.worked_layout_enabled or answered or lightweight or several_requests:
        return None
    if not _calculation(content, subject) or only_checks_stated_results(content):
        return None
    if asks_answer_only(content) and subject in _ANSWER_ALONE:
        return None  # the answer alone (``with_layout_contract``)
    _stem, parts = labelled_part_texts(content)
    return WorkedLayout(
        law_heading=subject == "physics",
        asked=rounding_asked(content),
        question_parts=parts or _one_problem_questions(content) or one_problem_questions(content),
        column_vectors=writes_column_vectors(content),
        subject_notes=_subject_notes(subject),
    )


def _one_problem_questions(content: str) -> tuple[str, ...]:
    """The questions of one problem the turn's plan reads in ``content`` (none for another
    text, or a message of separate requests)."""
    reading = current_turn_reading()
    if reading is None or reading.text != content:
        return ()
    return reading.plan.questions()


def _subject_notes(subject: str | None) -> tuple[str, ...]:
    """The subject's notes for a working nothing checked (physics' momentum steps)."""
    hints = SUBJECT_HINTS.get(subject or "")
    return hints.worked if hints is not None else ()


def _all_subject_notes() -> frozenset[str]:
    return frozenset(note for hints in SUBJECT_HINTS.values() for note in hints.worked)


def checks_stated_results(
    content: str, subject: str | None, *, answered: bool, lightweight: bool
) -> bool:
    """A calculation turn nothing verified whose message only states the student's results
    to check: the reply compares each with the right one, and works nothing again. A
    verified check ("check my answer: x = 6") is the solver's, laid out as its replies are."""
    return (
        not answered
        and not lightweight
        and only_checks_stated_results(content)
        and _calculation(content, subject)
    )


def _calculation(content: str, subject: str | None) -> bool:
    """The readers say the message is a question to work, with a number in it."""
    if not any(char.isdigit() for char in content) or teaching_of(content):
        return False
    return (
        (subject in _STEM_SUBJECTS and not _word_cue_only(content))
        or is_school_exercise(content)
        or (is_science_question(content) and _QUANTITY.search(content) is not None)
    )


def _word_cue_only(content: str) -> bool:
    """The subject order named the subject from a word alone ("study chemistry"): the
    message is about the subject, not a calculation in it (``chemistry_question``)."""
    reading = current_turn_reading()
    return (
        reading is not None
        and reading.text == content
        and reading.subject_reason in (_WORD_CUE_REASONS)
    )


def states_a_quantity(content: str) -> bool:
    """A number with a unit after it ("36 cm", "10 ohm", "4X"): a value to work with, where a
    digit inside a formula (CH3CH2CH2OH) or a grade ("grade 11") is none."""
    return _QUANTITY.search(content) is not None


def with_worked_contract(
    messages: list[dict[str, str]], layout: WorkedLayout | None = None
) -> list[dict[str, str]]:
    """The prompt with the block's contract beside the user's message; for a question in
    lettered parts, the note naming them (``WORKED_PARTS_NOTE``), for one written in column
    vectors, the note keeping them (``WORKED_COLUMN_VECTORS_NOTE``), and the subject's own notes
    (``SubjectHints.worked``)."""
    note_prompt_rule("subject.worked")
    messages = inject_before_last_user(messages, WORKED_BLOCK_CONTRACT)
    if layout is not None and layout.question_parts:
        messages = inject_before_last_user(messages, worked_parts_note(layout.question_parts))
    if layout is not None and layout.column_vectors:
        note_prompt_rule("subject.worked_columns")
        messages = inject_before_last_user(messages, WORKED_COLUMN_VECTORS_NOTE)
    for note in layout.subject_notes if layout is not None else ():
        messages = inject_before_last_user(messages, note)
    return messages


# The subjects whose "just the answer" drops the worked block (STEM live QA, 2026-12-17);
# maths keeps its own.
_ANSWER_ALONE = frozenset({"physics", "chemistry"})


def asks_its_answer_alone(
    content: str, subject: str | None, *, lightweight: bool = False, several_requests: bool = False
) -> bool:
    """A calculation ``worked_layout`` would lay out, but for its ask of the answer alone: on
    a light turn, or one message of several requests (a sum and a poem), never, as there it
    lays out none either (review of #3116)."""
    return (
        not (lightweight or several_requests)
        and subject in _ANSWER_ALONE
        and asks_answer_only(content)
        and _calculation(content, subject)
        and not only_checks_stated_results(content)
    )


def with_layout_contract(
    messages: list[dict[str, str]],
    layout: WorkedLayout | None,
    content: str,
    subject: str | None,
    *,
    lightweight: bool = False,
    several_requests: bool = False,
) -> list[dict[str, str]]:
    """The prompt with the turn's ```worked contract (``layout``), or, for a calculation
    whose student asks for its answer alone (``asks_its_answer_alone``), the note that says
    so (``ANSWER_ONLY_NOTE``), once; else as it is."""
    if layout is not None:
        return with_worked_contract(messages, layout)
    alone = asks_its_answer_alone(
        content, subject, lightweight=lightweight, several_requests=several_requests
    )
    if not alone or any(message.get("content") == ANSWER_ONLY_NOTE for message in messages):
        return messages
    note_prompt_rule("subject.answer_only")
    return inject_before_last_user(messages, ANSWER_ONLY_NOTE)


def with_question_in_parts_note(
    messages: list[dict[str, str]], questions: Sequence[str]
) -> list[dict[str, str]]:
    """The prompt with the note that one problem's questions are one question in parts
    (``TurnPlan.one_problem``), for a verified reply the model writes."""
    note_prompt_rule("subject.question_in_parts")
    return inject_before_last_user(messages, question_in_parts_note(questions))


def with_result_check_contract(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """The prompt with the check's contract beside the user's message."""
    note_prompt_rule("subject.result_check")
    return inject_before_last_user(messages, RESULT_CHECK_CONTRACT)


def without_worked_contract(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The prompt without it (and its notes, the answer-only note among them): a tool
    verified the turn after it was built, or the read asks for no result worked out."""
    notes = {
        WORKED_BLOCK_CONTRACT,
        WORKED_COLUMN_VECTORS_NOTE,
        ANSWER_ONLY_NOTE,
        *_all_subject_notes(),
    }

    def contract(content: Any) -> bool:
        # A note is a string; a message with a photo holds a list of parts, which a set
        # cannot hold: "can u try that chart again" with the worksheet photo back in its
        # prompt failed the turn (QA chat, 2026-12-09).
        return isinstance(content, str) and (
            content in notes or content.startswith(WORKED_PARTS_NOTE)
        )

    return [message for message in messages if not contract(message.get("content"))]
