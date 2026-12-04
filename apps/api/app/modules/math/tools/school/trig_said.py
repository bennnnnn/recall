"""Whether a trig equation's message says anything beyond the equation.

A trig equation alone ("solve tan x = 3", "find the general solution of 2 sin x = 1") has
all its real solutions for its answer. Anything else the message says may bound them: an
interval in words the readers do not take ("from 0 through 360", "btw 0 and 360", "0-360"),
a kind of angle ("for acute x", "over one full turn") or a word that changes the ends
("strictly between"). The general solution's card stood over working on [0°, 360°]
(stem-math-b#46, 2026-12-03; review of #2784). So the server's general solution, or its
reading of an interval in words, stands only when nothing but the equation, that interval
and the words of an ask for it remain; otherwise the reading declines and the model's own
card stands. The bounds are not listed: any number or any other word is "more".
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from itertools import pairwise

from app.modules.turn_reading.answer_form import orders_the_answer
from app.services.stem.rounding_rule import precision_only

_MAX_TEXT = 2000
_TOKEN = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]+|\S")
# Where one clause ends: punctuation, never a decimal point.
_CLAUSE = re.compile(r"((?<!\d)[,.;!?\n]|[,.;!?\n](?!\d))")
_RELATIONS = frozenset("=<>≤≥")
# The most words an order about the answer is read in.
_ORDER_WORDS = 12
# A form to answer in: "in degrees", "as a fraction", "in radians".
_FORM_ONLY = re.compile(r"(?:in|as)\s+(?:an?\s+)?\w+(?:\s+form)?\s*[.!?]*", re.IGNORECASE)
# A trig function by name, never inside a word ("cost", "total_cost", "using", "sinh").
TRIG_NAME = r"(?<![A-Za-z_])(?:sin|cos|tan|cot|sec|csc)(?![a-z])"
# The function names an equation is written with.
_FUNCTIONS = frozenset(
    "sin cos tan cot sec csc cosec arcsin arccos arctan asin acos atan sinh cosh tanh "
    "ln log sqrt pi".split()
)
# The words of an ask for all of an equation's solutions.
_ASKING = frozenset(
    """
    solve find the general solution solutions all real values value of for and please pls
    what is are it if where when give state determine calculate work out me equation this
    angle angles can you help with answer over number numbers hi hello hey thanks thank
    thx exactly explain to reals trig trigonometric how do i in degree degrees radian radians
    """.split()
)


# A variable spelled out: "sin(theta) = 1/2".
_GREEK = frozenset(
    "alpha beta gamma delta epsilon theta lambda mu phi psi omega rho sigma tau".split()
)


def _mathy(piece: str) -> bool:
    """A piece an equation is written with: a number, a letter, a function, a sign."""
    if piece[0].isdigit() or piece.lower() in _FUNCTIONS:
        return True
    if piece.isalpha():
        return len(piece) == 1 or piece.lower() in _GREEK
    # Punctuation ends the equation: "tan x = 3, 0 to 360".
    return piece not in ",.;:?!¿¡"


def says_more_than(text: str, read: Iterable[str]) -> bool:
    """``text`` says more than its trig equation and the phrases already ``read`` (an
    interval in words): a number or a word beyond the words of an ask."""
    rest = text[:_MAX_TEXT]
    for phrase in read:
        rest = rest.replace(phrase, " ")
    # An order about the answer's form ("show working") says nothing of the solutions.
    parts = _CLAUSE.split(rest)
    rest = "".join(part if _CLAUSE.fullmatch(part) else _beyond_the_order(part) for part in parts)
    pieces = _TOKEN.findall(rest)
    # The equation: the run of maths pieces around its relation sign.
    keep = [True] * len(pieces)
    relations = [index for index, piece in enumerate(pieces) if piece in _RELATIONS]
    # One equation: a second one, or a condition ("for x > 180"), says more.
    if any(_mathy_gap(pieces, a, b) for a, b in pairwise(relations)):
        return True
    for index, piece in enumerate(pieces):
        if piece not in _RELATIONS:
            continue
        start = index
        while start > 0 and _mathy(pieces[start - 1]):
            start -= 1
        end = index
        while end + 1 < len(pieces) and _mathy(pieces[end + 1]):
            end += 1
        for spot in range(start, end + 1):
            keep[spot] = False
    for piece, kept in zip(pieces, keep, strict=True):
        if not kept or not (piece[0].isdigit() or piece.isalpha()):
            continue
        if piece[0].isdigit() or (len(piece) > 1 and piece.lower() not in _ASKING):
            return True
    return False


def _mathy_gap(pieces: list[str], first: int, second: int) -> bool:
    """Two relation signs not of one statement: a word or a clause end stands between them
    ("sin x = 0.5 and cos x = 0"); "a = b = c" or "<=" is one."""
    return any(not _mathy(piece) for piece in pieces[first + 1 : second])


def _beyond_the_order(clause: str) -> str:
    """``clause`` without an order about the answer it opens with: the words after the
    order's precision or form stay to be read ("Give your answer to 1 dp where x is acute"
    keeps "where x is acute"), and an order with no precision ("show working") is all
    order (review of #2784)."""
    if not orders_the_answer(clause):
        return clause
    words = clause.split()
    # The longest order that ends on its precision or form: "to 1 decimal place", not "to 1
    # decimal". An order is short: only its first words are tried, so a long clause costs
    # no more than a short one.
    for end in range(min(len(words), _ORDER_WORDS), 0, -1):
        if orders_the_answer(" ".join(words[:end])) and _precise(words[:end]):
            return " ".join(words[end:])
    return ""


def _precise(words: list[str]) -> bool:
    """The words end on a precision or a form ("to 1 decimal place", "in degrees")."""
    for start in range(max(0, len(words) - _ORDER_WORDS), len(words)):
        tail = " ".join(words[start:])
        if precision_only(tail) is not None or _FORM_ONLY.fullmatch(tail):
            return True
    return False
