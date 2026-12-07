"""A number with only words after it, read in linear time (code scanning py/redos)."""

import time

import pytest

from app.modules.chat.worked.worked_answers import _NUMBER_AND_WORDS


@pytest.mark.parametrize(
    "text, matches",
    [
        ("20 N", True),
        ("12.5 east", True),
        ("3 m/s^2", True),
        ("1.5 \\times 10^3 N", True),
        ("20\\,N", True),
        ("20 \\, ~ N", True),
        ("2\\pi\\sqrt{L/g}", False),
        ("1/2 mv^2", False),
    ],
)
def test_number_and_words_reads_units(text: str, matches: bool) -> None:
    assert bool(_NUMBER_AND_WORDS.match(text)) is matches


@pytest.mark.wall_clock
def test_number_and_words_spaces_do_not_backtrack() -> None:
    hostile = "0" + " " * 5000 + "!"
    start = time.perf_counter()
    assert _NUMBER_AND_WORDS.match(hostile) is None
    assert time.perf_counter() - start < 1.0
