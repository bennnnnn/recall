"""A given's quote held to the question's own words.

A reader copies each given's words from the question, and the server finds them there
(``solve.grounded``). A reader sometimes stitches in a word from elsewhere: Haiku quoted the
ramp question's "the table, which is 1.25 m above the floor" as "table top, which is 1.25 m
above the floor", and the whole reading was refused (2026-12-18). A quote with digits that is
not in the question whole is held to its longest run of words that is: one that still holds a
number and at least one word beside it ("which is 1.25 m above the floor"). The number is
then checked against that run as before. A quote with no digits ("from rest", "two
resistors") states its value in words alone, and must be in the question whole.
"""

from __future__ import annotations

import re
import unicodedata

from app.services.formal.problem import FormalProblem

_DIGIT = re.compile(r"\d")


def _folded(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def held_quote(quote: str, question: str) -> str:
    """``quote``, or its longest run of words in ``question`` that holds a digit and another
    word; ``quote`` itself when it is whole in the question or no such run is."""
    folded = _folded(question)
    if not _DIGIT.search(quote) or _folded(quote) in folded:
        return quote
    words = quote.split()
    for size in range(len(words) - 1, 1, -1):
        for start in range(len(words) - size + 1):
            run = " ".join(words[start : start + size])
            if _DIGIT.search(run) and _folded(run) in folded:
                return run
    return quote


def with_held_quotes(problem: FormalProblem, question: str) -> FormalProblem:
    """``problem`` with each given's quote held to the question's words (``held_quote``)."""
    givens = [
        given.model_copy(update={"quote": held_quote(given.quote, question)})
        for given in problem.givens
    ]
    return problem.model_copy(update={"givens": givens})
