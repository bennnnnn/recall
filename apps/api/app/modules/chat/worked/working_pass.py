"""The working check over a reply's own working: one pure function, run in the SymPy pool.

Working the model wrote with no verified result behind it: a slip in one multiplication
carries into the answer, so it is put right and carried on, or named when it cannot be put
right in place (``working_fix``). Its final answer goes in the same card a verified one
does, without the check; each card is then the value its working's own method reaches with
the arithmetic redone (``chain_cards``), and the card is the working's last step
(``working_cards``). The card is not said again below the cards
(``worked_lead.drop_restated_tail``).

It reads every line of arithmetic and the units the working writes (Pint), so it runs off
the event loop, in the SymPy pool (``finalize_subjects.check_working``). Pure: text in, text
out.
"""

from __future__ import annotations

import re

from app.modules.chat.worked.chain_cards import held_to_chains
from app.modules.chat.worked.question_values import stated_pi
from app.modules.chat.worked.tex_arithmetic import taking_pi_as
from app.modules.chat.worked.worked_lead import drop_recap_tail, drop_restated_tail
from app.modules.chat.worked.working_approximations import corrected_approximations
from app.modules.chat.worked.working_cards import (
    held_cards,
    held_vector_sizes,
    without_unbacked_senses,
)
from app.modules.chat.worked.working_check import WrongStep, working_note, wrong_steps
from app.modules.chat.worked.working_fix import put_right
from app.modules.chat.worked.working_numbers import right_values
from app.modules.turn_reading.question_outline import ROMAN_NUMERALS
from app.services.part.answer_cards import land_part_answer_cards
from app.services.stem.answer_fence import answer_heading, land_answer_card
from app.services.stem.rounding_rule import asked_precision
from app.services.text.md_fence_scan import close_unclosed_fences


def checked_working(
    text: str,
    question: str,
    *,
    school: bool,
    laid_out: bool,
    answers_only: bool = False,
    decimal_comma: bool,
    by_question: bool = False,
) -> str:
    """``text`` with its working put right, its cards landed and held to the working, and
    one closing note naming what was corrected or what to check (the module docstring).
    Every check inside takes π as the question's own value of it where it states one, and
    holds a line or a card to it and to π itself (``either_pi``). ``by_question``: a worksheet's
    reply, where what follows the last card is another question's answer and stays."""
    with taking_pi_as(stated_pi(question)):
        return _checked_working(
            text,
            question,
            school=school,
            laid_out=laid_out,
            answers_only=answers_only,
            decimal_comma=decimal_comma,
            by_question=by_question,
        )


def _checked_working(
    text: str,
    question: str,
    *,
    school: bool,
    laid_out: bool,
    answers_only: bool = False,
    decimal_comma: bool,
    by_question: bool = False,
) -> str:
    # A decimal given for an exact value is the server's to get right.
    text = corrected_approximations(text)
    # A wrong number in a step is put right, and the lines built on it after it; a step that
    # cannot be put right in place, or whose number is still written after it, is named.
    text, carried_note = put_right(text, question)
    note = carried_note or working_note(text, question)
    # A reply in parts gets a card under each part's Answer heading.
    text = _carded(text, school, answers_only)
    # The card is the working's last step: an expression left unworked and a card that is
    # not its value (``working_cards``).
    text, card_note = held_cards(text, question)
    # Then each card is the value its working's own method reaches, worked again at full
    # precision, its units with it; a corrected card names what it corrected, in place of
    # the step's note. Last, so no arithmetic of a single step undoes a conversion it put in.
    text, chain_notes = held_to_chains(text, question, asked_precision(question))
    text = without_unbacked_senses(held_vector_sizes(text))
    # A card the chain set right takes no step's note about it, named or not: the step's
    # "Check the answer: …, not 92.40 min" named the card's old value too (review of #2705).
    note = chain_notes.corrected if chain_notes.changed else note or card_note or chain_notes.slip
    if not by_question:
        text = drop_restated_tail(text, question, decimal_comma=decimal_comma)
    if laid_out and not by_question:
        # The working said again after the cards goes (``worked_lead.drop_recap_tail``).
        text = drop_recap_tail(text, question, decimal_comma=decimal_comma)
    for line in (note, chain_notes.claim):
        if line:
            text = with_closing_note(text, line)
    return text


# A page's question: "### 2. Box pushed with a force", "## (b) Speed", "### ii. Energy".
_NUMBERED_HEADING = re.compile(
    rf"^(?=#{{2,4}} (?:(?:\d{{1,2}}|(?i:{ROMAN_NUMERALS}))[.)]|\([a-z]+\)) )", re.MULTILINE
)


def _bare_answer(section: str) -> bool:
    """An Answer heading of no letter stands in ``section``."""
    return any(answer_heading(line) is not None for line in section.split("\n"))


def _carded(text: str, school: bool, answers_only: bool) -> str:
    """``text`` with its Answer in a card; a photographed page's questions, two or more
    numbered headings over an Answer each, get one apiece, not the last alone (2026-12-25).
    ``answers_only``: the server laid the reply out, so every line under Answer is one."""

    def landed(part: str) -> str:
        return land_part_answer_cards(part, answers_only=answers_only) or land_answer_card(
            part, None, school=school, answers_only=answers_only
        )

    # What stands above the first heading answers no question of its own.
    lead, *headed = _NUMBERED_HEADING.split(text)
    sections: list[str] = []
    for section in headed:
        # "#### (b) … **Answer (b)**" after (a)'s: one question's parts, carded together.
        if (
            sections
            and not section.lstrip("# ")[0].isdigit()
            and "**Answer (" in section
            and not _bare_answer(sections[-1])
        ):
            sections[-1] += section
        else:
            sections.append(section)
    answered = ["**Answer (" in section or _bare_answer(section) for section in sections]
    # Every answer lettered: one question's parts, under headings or not.
    parts = all(
        "**Answer (" in section for section, holds in zip(sections, answered, strict=True) if holds
    )
    if sum(answered) < 2 or parts:
        return landed(text)
    return lead + "".join(
        landed(section) if holds else section
        for section, holds in zip(sections, answered, strict=True)
    )


def checked_sums(text: str, question: str) -> str:
    """A school reply that works no solution (an explanation): each sum it writes, in maths
    or in a sentence, put right with what is built on it, or named; no card is landed."""
    with taking_pi_as(stated_pi(question)):
        return _checked_sums(text, question)


def _checked_sums(text: str, question: str) -> str:
    steps = wrong_steps(text, question)
    # A wrong sum beside its right value is quoted on purpose ("many students get 3 + 4 * 2
    # = 14, but the answer is 11"): the explanation stands as written.
    if steps and _says_right_value(text, steps[0]):
        return text
    text, note = put_right(text, question)
    note = note or working_note(text, question)
    return with_closing_note(text, note) if note else text


def _says_right_value(text: str, step: WrongStep) -> bool:
    # The ramp slip's own "1.60" is no right value (``right_values``, review of #2981).
    return any(
        re.search(rf"(?<![\d.,]){re.escape(right.lstrip('-'))}(?![\d]|[.,]\d)", text)
        for right in right_values(step.value, step.shown)
    )


def with_closing_note(text: str, note: str) -> str:
    """``text`` with ``note`` after it, never inside a fence the reply left open: that fence
    is closed first, as the closer would close it (a card cut off at the length limit kept
    "Check the answer: …" as its last line, review of #2592)."""
    return f"{close_unclosed_fences(text).rstrip()}\n\n{note}"
