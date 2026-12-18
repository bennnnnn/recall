"""A given's quote held to the question's own words.

A reader copies each given's words from the question, and the server finds them there
(``solve.grounded``). A reader sometimes stitches in a word from elsewhere: Haiku quoted the
ramp question's "the table, which is 1.25 m above the floor" as "table top, which is 1.25 m
above the floor", and the whole reading was refused (2026-12-18). A quote with digits that is
not in the question whole is held to its longest run of words that is: one that still holds a
number and at least one word beside it ("which is 1.25 m above the floor"). The number is
then checked against that run as before. A quote with no digits ("from rest", "two
resistors") states its value in words alone, and must be in the question whole.

A word the run leaves out must not point elsewhere: one the question writes ("B" of "car B
moves at 20 m/s", where the question says "car A moves at 20 m/s and car B moves at 30 m/s")
must stand beside the run on its side, before the question's previous number or its next.
Else the quote names a value the question gives something else, and it is kept whole, so the
reading is refused (review of #3129). A word the question never writes ("top") points nowhere.
"""

from __future__ import annotations

import re
import unicodedata

from app.services.formal.evidence import number_tokens
from app.services.formal.problem import FormalProblem

_DIGIT = re.compile(r"\d")
_WORD = re.compile(r"\w+")


def folded(text: str) -> str:
    """``text`` as quotes are compared: NFKC, case-folded, its blanks one space."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def held_quote(quote: str, question: str) -> str:
    """``quote``, or its longest run of words in ``question`` that holds a digit and another
    word, its left-out words beside it there; ``quote`` itself when it is whole in the
    question or no such run is."""
    text = folded(question)
    if not _DIGIT.search(quote) or folded(quote) in text:
        return quote
    words = quote.split()
    for size in range(len(words) - 1, 1, -1):
        for start in range(len(words) - size + 1):
            run = folded(" ".join(words[start : start + size]))
            if (
                _DIGIT.search(run)
                and run in text
                and _points_here(words[:start], words[start + size :], run, text)
            ):
                return " ".join(words[start : start + size])
    return quote


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text))


def _points_here(left: list[str], right: list[str], run: str, text: str) -> bool:
    """Each word left out of the quote that ``text`` writes stands beside one of ``run``'s
    places in ``text`` on its own side, before the number before it or after it."""
    written = _words(text)
    before = _words(folded(" ".join(left))) & written
    after = _words(folded(" ".join(right))) & written
    if not before and not after:
        return True
    numbers = [token.span() for token in number_tokens(text)]
    at = text.find(run)
    while at >= 0:
        end = at + len(run)
        previous = max((stop for _, stop in numbers if stop <= at), default=0)
        following = min((begin for begin, _ in numbers if begin >= end), default=len(text))
        if before <= _words(text[previous:at]) and after <= _words(text[end:following]):
            return True
        at = text.find(run, at + 1)
    return False


def with_held_quotes(problem: FormalProblem, question: str) -> FormalProblem:
    """``problem`` with each given's quote held to the question's words (``held_quote``)."""
    givens = [
        given.model_copy(update={"quote": held_quote(given.quote, question)})
        for given in problem.givens
    ]
    return problem.model_copy(update={"givens": givens})
