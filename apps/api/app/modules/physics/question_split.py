"""How a physics question in parts splits: its givens, each part's ask, and each part's
reading with the later asks out. ``split_parts`` solves each part from these; the subject
gate asks ``reads_in_parts`` whether a lettered question is physics at all.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.physics.ask import SENTENCE
from app.modules.physics.binding import bind_physics_intent
from app.modules.physics.numbers import normalize_physics_units
from app.modules.physics.sentence_asks import asks_something
from app.services.stem.question_parts import PART_LETTER, PartLabel, part_labels

# A part this reader solves on its own is lettered: "a) What is…", "(b) the moon…", "c. input
# work" (``question_parts.part_labels``, every subject's one label set).
_LETTER = re.compile(PART_LETTER)
# The most parts a question is split into.
MAX_PARTS = 8


@dataclass(frozen=True)
class QuestionParts:
    """A question split into its givens and its parts' asks."""

    givens: str
    asks: list[str]
    # The question without the asks after each part: its own and the earlier ones,
    # with every given wherever it was written.
    through: list[str]


def question_sentences(text: str) -> list[str]:
    """The question's sentences, stripped, empty ones dropped."""
    return [match.group().strip() for match in SENTENCE.finditer(text) if match.group().strip()]


def lettered_parts(text: str) -> list[PartLabel]:
    """The question's lettered part labels, in order: "a)", "(b)", "c." (no roman numeral)."""
    return [label for label in part_labels(text, inline=True) if _LETTER.fullmatch(label.name)]


def split_question(text: str) -> QuestionParts | None:
    """The givens, each part's ask, and each part's reading with the later asks out.

    A sentence that asks nothing is a given wherever it stands: "(Take g = 10 m/s²)"
    after the last part holds for every part, and read as that part's alone, the first
    part was solved with 9.8 (review, 2026-10-29).
    """
    labels = lettered_parts(text)
    letters = [label.name for label in labels]
    if len(labels) >= 2 and letters == list("abcdefgh"[: len(labels)]):
        ends = [label.start for label in labels[1:]] + [len(text)]
        stem = text[: labels[0].start].strip()
        asks: list[str] = []
        givens: list[str] = [stem] if stem else []
        for label, end in zip(labels, ends, strict=True):
            sentences = question_sentences(text[label.end : end].strip(" \t\n,;"))
            if not sentences:
                return None
            # A part's first sentence is its ask, with or without a question word.
            asks.append(sentences[0])
            givens.extend(sentence for sentence in sentences[1:] if not asks_something(sentence))
        tail = " ".join(givens[1:] if stem else givens)
        through = [
            " ".join([stem, *asks[: number + 1], tail]).strip() for number in range(len(asks))
        ]
        return QuestionParts(" ".join(givens), asks, through)
    sentences = question_sentences(text)
    asking = [asks_something(sentence) for sentence in sentences]
    # Past the most parts it solves, nothing is split: no quadratic work on many asks.
    if not 2 <= sum(asking) <= MAX_PARTS:
        return None
    asks = [sentence for sentence, asks_one in zip(sentences, asking, strict=True) if asks_one]
    through = []
    for number in range(len(asks)):
        later = set(asks[number + 1 :])
        through.append(" ".join(sentence for sentence in sentences if sentence not in later))
    stated = " ".join(
        sentence for sentence, asks_one in zip(sentences, asking, strict=True) if not asks_one
    )
    return QuestionParts(stated, asks, through)


def reads_in_parts(text: str) -> bool:
    """A lettered question one of whose parts a law reads: physics, though the whole is
    read by none ("What is her weight on: a) the earth, where g = 10 m/s²? b) the moon…")."""
    if len(lettered_parts(text)) < 2:
        return False
    parts = split_question(normalize_physics_units(text))
    return parts is not None and any(
        bind_physics_intent(f"{parts.givens} {ask}") is not None for ask in parts.asks
    )
