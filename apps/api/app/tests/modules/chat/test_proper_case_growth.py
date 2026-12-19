"""Putting a reply's capitals back reads it once, however many of its openers never close.

``restore_proper_case`` runs on every reply on the event loop. The spans it leaves as written
(maths, quotes, code) were one pattern whose ``\\(.*?\\)`` read on to the reply's end from every
``\\(`` no ``\\)`` followed, and to its line's end from every “ no ” closed: 26,000 characters of
unclosed ``\\(`` took 0.17 s, 104,000 took 2.7 s. Each is timed, best of three, at two sizes:
four times the text takes about four times as long when the scan is linear, sixteen when it
is quadratic (``test_regex_growth``'s bar). Every verdict is a ratio on the machine that runs
it, never a time.
"""

from __future__ import annotations

import time

import pytest

from app.modules.chat.proper_case import restore_proper_case

_SIZES = (1_000, 4_000)
_GROWS = 9.0


def _best_of_three(text: str) -> float:
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        restore_proper_case(text)
        best = min(best, time.perf_counter() - started)
    return best


@pytest.mark.wall_clock
@pytest.mark.parametrize(
    "unit",
    [
        "where \\(x is h₂o ",  # inline maths never closed
        "where \\[x is h₂o ",  # display maths never closed
        "so $$x and co₂, ",  # display dollars (each closes on the next)
        "he said “x is h₂o ",  # a quote never closed on one long line
        "he said ‘x is h₂o ",
        "where \\(x\\) is h₂o ",  # closed, for the bar's sake
    ],
)
def test_proper_case_grows_with_its_text(unit: str) -> None:
    small, large = (unit * count for count in _SIZES)
    _best_of_three(small)  # warm
    growth = _best_of_three(large) / _best_of_three(small)
    assert growth < _GROWS, f"{growth:.1f}x the time for 4x the text"


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        # An opener no closer follows keeps nothing; the prose after it is still read.
        ("\\(x h₂o and \\(y co₂", "\\(x H₂O and \\(y CO₂"),
        # The first closer after an opener ends its span, past any opener between.
        ("\\(h₂o \\( co₂\\) h₂o", "\\(h₂o \\( co₂\\) H₂O"),
        ("\\[h₂o\\] h₂o \\[co₂", "\\[h₂o\\] H₂O \\[co₂"),
        # An unclosed $$ is a $ span of nothing.
        ("h₂o $$ co₂", "H₂O $$ CO₂"),
        # A quote closes only on its own line; after a blank an opener may start a path.
        ("“h₂o\nco₂” and “h₂o”", "“H₂O\nCO₂” and “h₂o”"),
        ("x \\(a/h₂o co₂", "x \\(a/h₂o CO₂"),
    ],
)
def test_proper_case_keeps_what_it_kept(written: str, kept: str) -> None:
    assert restore_proper_case(written) == kept
