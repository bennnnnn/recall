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
must stand beside the run on its side, in its sentence, before the question's previous number
or its next ("Two cars, A and B, start together." names both cars, and no word of it points
at car A's 20). A name of one letter ("train Q") stands right beside its value: "Q at 60 km/h"
is not P's 60 of "P at 60 km/h and Q at 40 km/h". Else the quote names a value the question
gives something else, and it is kept whole, so the reading is refused (review of #3129). A
word the question never writes ("top") points nowhere.

A quote or a run is in the question only whole, on its words' and numbers' boundaries: "5 m
above the ground" is not in "15 m above the ground" (review of #3129).
"""

from __future__ import annotations

import re
import unicodedata

from app.services.formal.evidence import number_tokens
from app.services.formal.problem import FormalProblem

_DIGIT = re.compile(r"\d")
_WORD = re.compile(r"\w+")
# Where a sentence ends: a stop, a question or exclamation mark, a semicolon or a colon
# before a blank (never the point of "1.25").
_SENTENCE_END = re.compile(r"[.!?;:](?=\s)")


def folded(text: str) -> str:
    """``text`` as quotes are compared: NFKC, case-folded, its blanks one space."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def held_quote(quote: str, question: str) -> str:
    """``quote``, or its longest run of words in ``question`` that holds a digit and another
    word, its left-out words beside it there; ``quote`` itself when it is whole in the
    question or no such run is."""
    text = folded(question)
    if not _DIGIT.search(quote) or stands_in(folded(quote), text):
        return quote
    words = quote.split()
    for size in range(len(words) - 1, 1, -1):
        for start in range(len(words) - size + 1):
            run = folded(" ".join(words[start : start + size]))
            if _DIGIT.search(run) and _points_here(words[:start], words[start + size :], run, text):
                return " ".join(words[start : start + size])
    return quote


def stands_in(run: str, text: str) -> bool:
    """``run`` is in ``text`` whole (both ``folded``): never part of a longer word or number."""
    return bool(_places(run, text))


def _places(run: str, text: str) -> list[int]:
    """Each place ``run`` stands in ``text`` on its boundaries: no letter or digit glued on
    before it, no letter after it (a raised power folds to a digit: "m/s2"), and a number at
    either end whole ("5 m" is not in "15 m", "at 20" not in "at 200", "0.5" not in "10.5")."""
    if not run:
        return []
    places = []
    at = text.find(run)
    while at >= 0:
        end = at + len(run)
        before, after = text[max(0, at - 2) : at], text[end : end + 2]
        if not (_glued_before(run[0], before) or _glued_after(run[-1], after)):
            places.append(at)
        at = text.find(run, at + 1)
    return places


def _glued_before(first: str, before: str) -> bool:
    if not first.isalnum() or not before:
        return False
    if before[-1].isalnum():
        return True
    return first.isdigit() and len(before) == 2 and before[-1] in ".," and before[0].isdigit()


def _glued_after(last: str, after: str) -> bool:
    if not last.isalnum() or not after:
        return False
    if last.isdigit():
        return after[0].isdigit() or (after[0] in ".," and after[1:2].isdigit())
    return after[0].isalpha()


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text))


def _points_here(left: list[str], right: list[str], run: str, text: str) -> bool:
    """``run`` stands in ``text`` where each word left out of the quote that ``text`` writes
    stands beside it on its own side: in its sentence, before the number before it or after
    it, and a name of one letter right beside it."""
    written = _words(text)
    before = _words(folded(" ".join(left))) & written
    after = _words(folded(" ".join(right))) & written
    numbers = [token.span() for token in number_tokens(text)]
    stops = [match.end() for match in _SENTENCE_END.finditer(text)]
    for at in _places(run, text):
        end = at + len(run)
        previous = max((stop for stop in [0, *stops] if stop <= at), default=0)
        previous = max([previous, *(stop for _, stop in numbers if stop <= at)])
        following = min((stop for stop in [*stops, len(text)] if stop > end), default=len(text))
        following = min([following, *(begin for begin, _ in numbers if begin >= end)])
        ahead, behind = _WORD.findall(text[previous:at]), _WORD.findall(text[end:following])
        if (
            before <= set(ahead)
            and after <= set(behind)
            and _named_beside(before, ahead[-1:])
            and _named_beside(after, behind[:1])
        ):
            return True
    return False


def _named_beside(words: set[str], beside: list[str]) -> bool:
    """Each name of one letter among ``words`` is the word right beside the run."""
    return all(word in beside for word in words if len(word) == 1 and word.isalpha())


def with_held_quotes(problem: FormalProblem, question: str) -> FormalProblem:
    """``problem`` with each given's quote held to the question's words (``held_quote``)."""
    givens = [
        given.model_copy(update={"quote": held_quote(given.quote, question)})
        for given in problem.givens
    ]
    return problem.model_copy(update={"givens": givens})
