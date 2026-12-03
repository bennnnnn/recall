"""The questions a chemistry message asks, each as a reader takes it.

Its labelled parts, each with the statement before the first label, or else its question
sentences, each with the statements before it. A question that names no substance takes the one
the message named before it: "(b) How many moles are in 34 g of it?" is asked of the NH3 of part
(a). ``parts`` answers them one by one when each verifies; ``direct`` never lets an instant reply
answer fewer of them than the message asks. Every question counts, chemistry's or not: "What is
the molar mass of CO2? What is the molar mass of H2O? Which one is heavier?" was answered with
two cards and the third question never seen (review 2026-11-13).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.modules.chemistry.species_facts import named_species
from app.services.stem.question_parts import labelled_part_texts, labelled_parts

# A sentence ends at "?" or "!", or at a full stop before a capital ("… 0.010 M HCl. What …");
# a decimal point ("0.010") ends nothing.
_SENTENCE_END = re.compile(r"(?<=[?!])\s+|(?<=[A-Za-z0-9)\]%]\.)\s+(?=[A-Z])")


def _question_sentences(text: str) -> list[tuple[str, str]]:
    """Each sentence that asks something, with the statements before it."""
    statements: list[str] = []
    asked: list[tuple[str, str]] = []
    for sentence in (piece.strip() for piece in _SENTENCE_END.split(text)):
        if sentence.endswith("?"):
            asked.append((" ".join(statements), sentence))
        elif sentence:
            statements.append(sentence)
    return asked


def _question_sentence_count(text: str) -> int:
    """How many sentences of ``text`` ask something: ``_question_sentences`` counted, in one
    pass, without the statements each one carries."""
    return sum(1 for piece in _SENTENCE_END.split(text) if piece.strip().endswith("?"))


def question_count(text: str) -> int:
    """How many questions ``chemistry_questions`` reads in ``text``, in time linear in its
    length: building them carries the substance named before each, which grows with every
    question (0.64 s for a 3.6k-character message, audit 2026-11-25)."""
    _setup, labelled = labelled_part_texts(text)
    return len(labelled) if labelled else _question_sentence_count(text)


@dataclass(frozen=True)
class Question:
    """One question of the message: as asked (its setup before it), and as a reader takes it,
    with the substance the message named before it when it names none itself."""

    asked: str
    read: str


def _with_substance(asked: Iterable[tuple[str, str]]) -> list[Question]:
    questions: list[Question] = []
    said = ""
    for setup, question in asked:
        own = f"{setup} {question}".strip()
        before = named_species(f"{setup} {said}")
        carried = not named_species(own) and len(before) == 1
        read = f"{setup} For {before[0]}: {question}".strip() if carried else own
        questions.append(Question(own, read))
        said = f"{said} {question}"
    return questions


def chemistry_questions(text: str) -> tuple[Question, ...]:
    """The questions ``text`` asks: every labelled part, or every question sentence."""
    setup, labelled = labelled_part_texts(text)
    if labelled:
        return tuple(_with_substance((setup, part) for part in labelled))
    return tuple(_with_substance(_question_sentences(text)))


# Beside a verified result that answers one question of several.
MORE_QUESTIONS_NOTE = (
    "The message asks more questions than this verified result answers. Answer every question, "
    "in the message's order, and use this result for its own."
)


def asks_several(text: str) -> bool:
    """A cheap look first: two labels, or two question marks."""
    return labelled_parts(text) >= 2 or text.count("?") >= 2


def asks_more_questions(text: str, answers: str) -> bool:
    """``text`` asks more questions than ``answers`` has lines."""
    if not asks_several(text):
        return False
    lines = [line for line in answers.splitlines() if line.strip()]
    return question_count(text) > max(len(lines), 1)
