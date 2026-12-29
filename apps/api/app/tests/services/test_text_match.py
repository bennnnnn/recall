"""The one home of whole-word search."""

import pytest

from app.services.text.text_match import whole_word_index, word_index


@pytest.mark.parametrize(
    ("text", "word", "index"),
    [
        ("a cat", "cat", 2),
        ("concat cat", "cat", 7),
        ("2x + x", "x", 5),
        ("xa a a", "a a", 3),
        ("cats", "cat", -1),
        ("", "cat", -1),
    ],
)
def test_whole_word_index(text: str, word: str, index: int) -> None:
    assert whole_word_index(text, word) == index


def test_a_digit_ends_a_word_only_for_the_subject_readers() -> None:
    assert (word_index("2x", "x"), whole_word_index("2x", "x")) == (1, -1)
