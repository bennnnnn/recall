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


@pytest.mark.parametrize(
    ("text", "parts"),
    [
        # Answer options after the question asked: no parts (review of #2744).
        (
            "A car accelerates from rest to 20 m/s in 5 s. What is its acceleration?\n"
            "a. 2 m/s²\nb. 4 m/s²\nc. 5 m/s²\nd. 10 m/s²",
            0,
        ),
        ("How many neutrons does Na-23 have?\na. 11\nb. 12\nc. 23", 0),
        # Parts that ask, after a question too, are parts.
        ("What happens to the ball?\na. How long does it fall?\nb. How fast does it land?", 2),
        # Parts after a statement ask in the stem's words ("Find the").
        ("The angle is 30°. Find the\na. Angle of incidence\nb. Angle of reflection", 2),
        # Options however the question is closed (review of #2744, round 2).
        ("How many neutrons does Na-23 have? Choose the correct answer:\na. 11\nb. 12\nc. 23", 0),
        ("Find its acceleration.\na. 2 m/s²\nb. 4 m/s²\nc. 5 m/s²", 0),
        # Parts that are no bare answer stay parts.
        (
            "A girl has a mass of 50 kg. What is her weight?\n"
            "a. On the earth, where g = 10 m/s².\nb. On the moon, where g = 1.6 m/s².",
            2,
        ),
        ("A ball is dropped from 45 m. What is its speed?\na. after 1 s\nb. after 2 s", 2),
        ("Simplify the following?\na. 2x+3x\nb. 4y-y", 2),
        # Lettered options in brackets, on one line (STEM round, 2026-12-06: lena n127 and
        # ravi n32 got a working per option).
        ("What is the derivative of ln(x²) at x = 2? A) 1  B) 1/2  C) 2  D) 1/4", 0),
        ("a coin is flipped 3 times. P(3 heads)? A) 1/3 B) 1/6 C) 1/8 D) 1/2", 0),
        ("What is 1/2 + 1/4? (a) 3/4 (b) 1/6 (c) 2/6", 0),
        ("Which gas is a noble gas? (A) oxygen (B) argon (C) nitrogen", 0),
        # Bracketed values inside a sentence, or after a statement, are parts.
        ("Find the distance fallen after (a) 1 s (b) 2 s", 2),
        ("Reduce to lowest terms. (a) 6/8 (b) 10/15", 2),
        ("A ball is thrown at 20 m/s. (a) Find its max height. (b) Find its time of flight.", 2),
        # Parts after a whole question: named in words under small letters, roman numerals,
        # capitals with no question before them, fractions on dotted lines (review of #2899).
        ("What is the molar mass of each? (a) NaCl (b) KBr", 2),
        ("How many of each are in a Mg-24 atom? (i) protons, (ii) neutrons, (iii) electrons", 3),
        ("How many of each are in a Mg-24 atom? (I) protons (II) neutrons", 2),
        ("Find its speed after (A) 3 s (B) 5 s", 2),
        ("What is the simplest form of each? (a) 6/8 (b) 10/15", 2),
        ("A ball falls from rest. What is its speed after each time? (a) 1 s (b) 2 s", 2),
        ("Find the reciprocal of each fraction.\na. 2/3\nb. 5/7", 2),
        ("What is the simplest form of each?\na. 6/8\nb. 10/15", 2),
    ],
)
def test_answer_options_are_no_parts(text: str, parts: int) -> None:
    assert labelled_parts(text) == parts


def test_the_splitter_counts_asks_by_the_one_rule() -> None:
    """A line of values ending in "?" is no second ask, and in a lettered part it stays a
    given every part reads (S1-4: the splitter's copy read it as an ask)."""
    from app.modules.physics.split_parts import part_readings

    one_ask = (
        "How much heat is lost by a 2 kg copper bar cooling from 100 °C to 40 °C? c = 385 J/kg °C?"
    )
    assert part_readings(one_ask) == []
    lettered = (
        "A ball is dropped from 45 m.\na. How long does it take to land? g = 10 m/s²?\n"
        "b. How fast is it going when it lands?"
    )
    readings = part_readings(lettered)
    assert readings and all("g = 10" in reading for reading in readings)


def test_the_splitter_reads_parts_written_inline() -> None:
    """ "Find her weight a. on the earth ... b. on the moon ...": physics' splitter takes "a."
    after any word, as a whole a, b run whose parts each solve (review of #2744, round 2)."""
    from app.modules.physics.split_parts import part_readings

    question = (
        "A woman has a mass of 60 kg. Find her weight a. on the earth where g = 10 m/s² "
        "b. on the moon where g = 1.6 m/s²"
    )
    assert len(part_readings(question)) >= 2
