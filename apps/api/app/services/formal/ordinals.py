# ruff: noqa: RUF001, RUF002, RUF003 -- ordinals as the app's languages write them.
"""A number written as an ordinal is a position, never an amount.

"How far does it travel in the 3rd second?" asks about the interval from 2 s to 3 s; a setup
that takes "3rd second" for t = 3 s solves the distance in the first three seconds (9 m for
the right 5 m from rest at 2 m/s²), and two models of different companies read it so alike
(review of #3129). "The 5th floor", "the 10th day" are places in an order too. So a given
whose quote writes its number only as an ordinal is held to be no amount of anything
measured: the reading is refused (``solve._read_givens``), as a time of day is. A pure count
may still take it ("the 10th term": n = 10).

An ordinal is written as the app's languages write one after the digits: 3rd, 3e, 1er, 3ème,
3º/3ª (NFKC: 3o/3a), 3.º, 3er, 3-й, 3-я, 3-е, 3. saniye, 3'üncü, 3वें, 3ኛ. A number with a
unit ("3 s") or alone is an amount, and so is one whose ending is the given's own unit: an
alpha particle's "charge 2e" in e is two elementary charges, never the French "2e" (review
of #3129). Only the unit itself: "2nd second" stays an ordinal though pint reads "nd" as a
nanoday, as "2e" read in coulombs does.
"""

from __future__ import annotations

import math
import re
import unicodedata

from app.services.formal.evidence import number_tokens, parse_number

_ORDINAL = re.compile(
    r"(?<![\d.,])(?P<number>\d+)(?:"
    # English, French, Spanish and Portuguese (º and ª fold to o and a), with or without a dot.
    r"\.?(?:st|nd|rd|th|er|re|ère|ème|eme|e|nde?|o|a|ero|era)(?!\w)"
    # Russian: a case ending after a hyphen (never a cardinal's "-х", "-ти", "-ми").
    r"|-(?:й|я|е|го|му|ю|ой|ий|ый|ья|ье|ей)(?!\w)"
    # Turkish: a dot before a lowercase word, or an apostrophe's ending.
    r"|\.(?=\s+[a-zçğıöşü])|['\u2019]?(?:inci|ıncı|uncu|üncü|nci|ncı|ncu|ncü)(?!\w)"
    # Hindi and Amharic.
    r"|(?:वां|वाँ|वें|वीं|वा|वी|रा|री|रे|था|थी|थे)|ኛ"
    r")"
)


def written_as_ordinal(value: float, quote: str, unit: str = "") -> bool:
    """``quote`` writes ``value`` and every place it writes it is an ordinal, its ending not
    the given's own ``unit``."""
    text = unicodedata.normalize("NFKC", quote)
    ordinals = {
        match.start("number")
        for match in _ORDINAL.finditer(text)
        if not _the_unit(match.group(0)[len(match.group("number")) :], unit)
    }
    places = [
        token.start()
        for token in number_tokens(text)
        if (number := parse_number(token.group())) is not None
        and math.isclose(number, value, rel_tol=1e-9)
    ]
    return bool(places) and all(at in ordinals for at in places)


def _the_unit(ending: str, unit: str) -> bool:
    """``ending`` ("e" of "2e") is ``unit`` itself, as pint reads both; False when either
    does not read."""
    from pint.errors import PintError

    from app.services.formal.maths import as_quantity

    if not unit.strip():
        return False
    try:
        return bool(as_quantity(1.0, ending.lstrip(".")).units == as_quantity(1.0, unit).units)
    except (PintError, AttributeError, TypeError, ValueError, SyntaxError):
        return False  # an ending pint does not read ("ème") is no unit
