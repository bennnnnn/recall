"""One part-label set for every subject, and one ask rule for physics (structure audit S1-3,
S1-4): "a. … b. …" is two parts wherever a question is read, and a line of values only is no
ask, in the splitter as in the count."""

from __future__ import annotations

import pytest

from app.modules.physics.sentence_asks import asks_something
from app.services.stem.question_parts import labelled_part_texts, labelled_parts, part_labels


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("(a) find x (b) find y", ["a", "b"]),
        ("a) find x b) find y", ["a", "b"]),
        ("(i) protons, (ii) neutrons", ["i", "ii"]),
        # The dotted form, where a line or a sentence starts (physics read it, no other reader did).
        ("A ball falls 20 m.\na. How long does it fall?\nb. How fast does it land?", ["a", "b"]),
        ("A ball falls 20 m. a. How long? b. How fast?", ["a", "b"]),
        ("ii. the neutrons", ["ii"]),
    ],
)
def test_part_labels_read_every_form(text: str, names: list[str]) -> None:
    assert [label.name for label in part_labels(text)] == names


@pytest.mark.parametrize(
    "text",
    [
        "Solve for a. Then find b. Then c.",  # a letter ending a sentence names a variable
        "Plan A. Then Plan B. Done.",
        "Use the formula, i.e. the ideal gas law, e.g. for air.",
        "It costs 5 a. m. and b. m.",
    ],
)
def test_a_letter_and_a_stop_inside_a_sentence_is_no_part(text: str) -> None:
    assert labelled_parts(text) == 0


def test_dotted_parts_split_like_bracketed_ones() -> None:
    stem, parts = labelled_part_texts(
        "A car moves at 20 m/s.\na. Find its kinetic energy.\nb. Find its momentum."
    )
    assert stem == "A car moves at 20 m/s."
    assert parts == ("Find its kinetic energy.", "Find its momentum.")


@pytest.mark.parametrize(
    ("sentence", "asks"),
    [
        ("How much heat is lost?", True),
        ("Find the speed.", True),
        ("c = 385 J/kg °C?", False),  # values only, whatever mark ends it (2026-11-20)
        ("Is that right?", False),  # a check of the student's own answer
        ("The mass is 2 kg.", False),
    ],
)
def test_one_ask_rule(sentence: str, asks: bool) -> None:
    assert asks_something(sentence) is asks
