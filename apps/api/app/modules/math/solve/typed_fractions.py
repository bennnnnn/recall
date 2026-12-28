"""A fraction typed with a slash beside a division sign is one number.

A student writes ``3/4 ÷ 9/16`` for three quarters divided by nine sixteenths, the way the
book prints two fractions. Read with the slash as one more division, left to right, it
was ``3 ÷ 4 ÷ 9 ÷ 16``, a checked 1/192 for 4/3 (maths QA round, 2026-12-02); ``2 ÷ 1/4``
was a checked 1/2 for 8. A vulgar fraction (``½``) was already one number
(``unicode_normalize``); a typed one is now too, wherever a division sign, ``\\div`` or
"divided by" says the slash is not the operation. A mixed number (``2 1/2``) is one
number with it. A slash typed with spaces around it is an operator (``12 ÷ 3 / 4``), and
one that only joins letters or brackets (``x/2``, ``(x+1)/3``) or starts a power
(``1/2^3``, ``2/3 ^ 2``) is left to the parser's own order.
"""

from __future__ import annotations

import re

# The division the question writes in words or as the school sign.
_DIVISION = re.compile(r"÷|\\div(?![A-Za-z])|\bdivided\s+by\b", re.IGNORECASE)
# Whole numbers either side of a slash written tight, as a fraction is typed ("12 ÷ 3 / 4"
# spaces its slash as an operator), an optional whole part before them; not a piece of a
# decimal, a power, a name or a longer slash chain.
_TYPED_FRACTION = re.compile(
    # Right after "\\div" ("3/4\\div9/16") the "v" before the digits is the sign's own.
    r"(?:(?<=\\div)|(?<![\w.^/)]))"
    r"(?:(?P<whole>\d+)[ \t]+)?(?P<num>\d+)/(?P<den>\d+)"
    # Not before a name, a decimal, a bracket, a slash, a factorial, a percent or a power;
    # a command other than an operator (\pi) is a name too, and \times, \cdot or \div ends
    # the fraction as a sign would (review, #2687).
    r"(?![\w.(/!]|(?:[ \t]|\\[,;: ])*\\?%|[ \t]*(?:\^|\*\*)|"
    r"\\(?!(?:times|cdot|div)(?![A-Za-z]))[A-Za-z])"
)
# A root or a function right before the numerator: "√16/4" is √16 over 4, so the fraction
# is no number of its own ("Evaluate √16/4 ÷ 2" stays 1/2; review, #2687).
# An exponent's own first number: "2 ^ 1/2", "2**1/2" keep the parser's order, whatever
# division the line holds (review, #2687).
_CALL_BEFORE = re.compile(
    r"(?:√|\\?(?:sqrt|log|ln|lg|exp|sin|cos|tan|cot|sec|csc|arcsin|arccos|arctan)|\^|\*\*)[ \t]*$"
)


def group_divided_fractions(text: str) -> str:
    """``text`` with each typed fraction bracketed when it writes a division sign:
    ``3/4 ÷ 9/16`` is ``(3/4) ÷ (9/16)`` and ``2 ÷ 1 1/2`` is ``2 ÷ (1+1/2)``."""
    if _DIVISION.search(text) is None:
        return text

    def bracket(match: re.Match[str]) -> str:
        before, after = text[: match.start()].rstrip()[-1:], text[match.end() :].lstrip()[:1]
        if (before, after) == ("(", ")") or _CALL_BEFORE.search(text[: match.start()]):
            return match.group(0)  # already one number, "(3/4)", or a call's argument
        fraction = f"{match['num']}/{match['den']}"
        whole = match["whole"]
        return f"({whole}+{fraction})" if whole else f"({fraction})"

    return _TYPED_FRACTION.sub(bracket, text)
