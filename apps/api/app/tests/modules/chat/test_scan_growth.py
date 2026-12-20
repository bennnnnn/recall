"""The reply's own scanners read a long line or paragraph once, not once a mark.

``test_regex_growth`` holds every pattern a pass runs on the loop to its text's length; these
are the scanners written as functions. Each walked to the end of its line or paragraph for
every mark it met: an inline code span read where its paragraph ended for every backtick (a
paragraph of 4,000 short lines with a code span each, 32,000 characters, took 1.1 s to
read), a dollar's line was copied once a dollar, a closer was searched for from every
unclosed ``\\(``, and a search for code inside a formula ran on to the end of its line. Each is
timed, best of three, at two sizes: four times the text takes about four times as long
when the scan is linear, sixteen when it is quadratic. Every verdict is a ratio on the
machine that runs it, never a time.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from app.modules.chat.reply_links import place_marks_only
from app.services.text.inline_code import read_inline_code_span

pytestmark = pytest.mark.wall_clock

# Large enough that the quadratic part shows past the bar: at 1,000 -> 4,000 a revert of one
# fix alone grew 4.6x to 5.9x (review of #3141); at these sizes main's scanners grew 13x to
# 16x and the linear ones 2x to 5x.
_SIZES = (2_000, 8_000)
# Linear is about 4; quadratic about 16 (``test_regex_growth``'s bar).
_GROWS = 9.0


def _every_code_span(text: str) -> None:
    """Read the text's code spans as a caller does: a span is skipped whole."""
    index = 0
    while index < len(text):
        end = read_inline_code_span(text, index) if text[index] == "`" else None
        index = end if end is not None else index + 1


def _best_of_three(scan: Callable[[str], object], text: str) -> float:
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        scan(text)
        best = min(best, time.perf_counter() - started)
    return best


@pytest.mark.parametrize(
    ("scan", "unit"),
    [
        (_every_code_span, "Run `cmd --x` now.\n"),  # a paragraph of lines
        (_every_code_span, "use `x` then "),  # one long line
        (place_marks_only, "where \\(x is "),
        (place_marks_only, "where \\[x is "),
        (place_marks_only, "so $x$ and $5 then "),
    ],
)
def test_scan_grows_with_its_text(scan: Callable[[str], object], unit: str) -> None:
    small, large = (
        # A link, so the link pass reads the prose at all.
        "See [Paris](check). " + unit * count
        for count in _SIZES
    )
    _best_of_three(scan, small)  # warm
    growth = _best_of_three(scan, large) / _best_of_three(scan, small)
    assert growth < _GROWS, f"{growth:.1f}x the time for 4x the text"
