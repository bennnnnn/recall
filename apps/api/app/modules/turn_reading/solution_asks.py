"""Whether a solve's message asks for its unknowns as they are, or for anything else of them.

A solve's card is the unknowns' values. Any other ask about them is a different answer: a
value made from them ("Solve 2x+1=7. What is x squared?" had x = 3 as its checked card over
working that ended at x² = 9), one solution picked from several ("the larger root of
x^2 - 5x + 6 = 0", "Which root is larger?"), or a property ("Is x even?"). The asks are not
listed: the message's words about the solution (its unknown letters, an expression of them,
or "the root", "the answer", "the value") are read clause by clause, and a clause that says
anything about them beyond asking for them makes the reading decline. The model's own card
then stands (live STEM test, 2026-12-03; review of #2779).

Only clauses that name the solution count, so a greeting, "step by step" or "thanks" asks
nothing of it; an order about the answer's form ("Give your answer to 3 decimal places") is
the answer's (``answer_form``); and the equation, or one of its sides said again ("by
factoring x^2 - 9"), is the problem itself. Spoken maths is the caller's to write as maths
first ("x squared" is x^2).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.turn_reading.answer_form import orders_the_answer

_MAX_TEXT = 2000
# A LaTeX command is one token of maths: "\\leq", "\\frac", "\\in".
_TOKEN = re.compile(r"\\[A-Za-z]+|\d+(?:\.\d+)?|[^\W\d_]+(?:['\u2019][^\W\d_]+)*|\S")
# A run with one of these is the equation, an inequality or a condition on the unknown
# ("x in R", written with its set sign), never an ask about it.
# The pieces a value is made of: numbers, letters, functions, a root sign.
_PIECES = re.compile(r"\\[A-Za-z]+|\d+(?:\.\d+)?|[^\W\d_]+|√")
_STATEMENT = re.compile(r"[=<>≤≥≠∈]|\\(?:le|leq|ge|geq|lt|gt|ne|neq|in|approx|mathbb)(?![A-Za-z])")
_CLAUSE_ENDS = frozenset(".,;:?!¿¡")
# The function names maths is written with.
_FUNCTIONS = frozenset("sin cos tan cot sec csc ln log sqrt exp abs pi".split())
# The words that name the solution itself.
_SOLUTION_WORDS = frozenset(
    """
    answer answers result results root roots solution solutions zero zeros zeroes value values
    """.split()
)
# What may be asked of a solution beyond itself, besides a value written in maths: its
# operations and properties ("the square of x", "double x", "x in base 2", "is x even?").
# A closed class, the maths' own words, never the ways of asking.
_OF_THE_SOLUTION = frozenset(
    """
    square squared cube cubed double twice triple half times plus minus divided power base
    even odd prime integer whole reciprocal inverse sum product difference sign
    """.split()
)
# The words of an ask for the solution: "find all real x such that", "what are the roots of",
# "solve for x", "where x is a real number".
_ASKING = frozenset(
    """
    solve find what s is are calculate compute determine work out give state evaluate get
    what's whats
    tell me the a an of for and if when where given that then also now please pls in to
    its their all both this these real such number numbers final or
    """.split()
)


@dataclass(frozen=True)
class _Run:
    """A run of maths in the message, or one word or sign outside it."""

    text: str
    maths: bool


def _mathy(token: str, names: set[str], depth: int) -> bool:
    """A token maths is written with: a number, a letter or letters of the unknowns ("xy",
    "ax"), a function, a sign, or punctuation inside brackets ("f(x,2)")."""
    if token[0].isdigit() or token[0] == "\\" or token.lower() in _FUNCTIONS:
        return True
    if token[0].isalpha():  # a word, "what's" with its apostrophe
        return token.isalpha() and (len(token) == 1 or set(token.lower()) <= names)
    return depth > 0 or token not in _CLAUSE_ENDS


_OPENING, _CLOSING = frozenset("([{"), frozenset(")]}")


def _runs(text: str, names: set[str]) -> list[_Run]:
    runs: list[_Run] = []
    depth = 0
    for piece in _TOKEN.findall(text[:_MAX_TEXT]):
        maths = _mathy(piece, names, depth)
        depth = max(0, depth + (piece in _OPENING) - (piece in _CLOSING))
        if maths and runs and runs[-1].maths:
            runs[-1] = _Run(f"{runs[-1].text} {piece}", True)
        else:
            runs.append(_Run(piece, maths))
    return runs


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def _sides(runs: list[_Run]) -> set[str]:
    """Each side of each equation in the message, written compactly."""
    sides: set[str] = set()
    for run in runs:
        if run.maths and _STATEMENT.search(run.text):
            sides.update(part for part in _STATEMENT.split(_compact(run.text)) if part)
    return sides


def _clauses(runs: list[_Run]) -> list[list[_Run]]:
    clauses: list[list[_Run]] = [[]]
    for run in runs:
        if not run.maths and run.text in _CLAUSE_ENDS:
            clauses.append([])
        else:
            clauses[-1].append(run)
    return clauses


def asks_more_than_the_unknowns(text: str, unknowns: set[str], own: tuple[str, ...] = ()) -> bool:
    """``text`` asks something of its equation's solution other than the solution: a value
    made from the unknowns anywhere ("Solve 2x+1=7 and find x^2"), one solution picked by
    order where the equation is asked ("the larger root of", "for the larger x"), or, in a
    clause after the equation, anything said of the solution but asking for it ("Square the
    answer.", "Is x even?"). ``own``: the reading's sides, written as the text writes them."""
    names = {unknown.lower() for unknown in unknowns}
    runs = _runs(text, names)
    # The reading's own sides too: "roots of x^2 - 4" writes no equation.
    sides = _sides(runs) | {_compact(side) for side in own}
    clauses = _clauses(runs)
    asked_at = next(
        (index for index, clause in enumerate(clauses) if any(_statement(run) for run in clause)),
        len(clauses),
    )
    for index, clause in enumerate(clauses):
        said = _said(clause, names, sides)
        if orders_the_answer(" ".join(run.text for run in clause)):
            continue
        if said.made or (said.named and said.picked):
            return True
        if index > asked_at and (
            said.asked_side or ((said.named or said.pronoun) and said.property)
        ):
            return True
    return False


# The verbs that ask for a value: a side of the equation asked by one is asked, not restated
# ("Solve x+y=5, x-y=1. Find x - y."; "by factoring x^2 - 9" restates it).
_ASKS_A_VALUE = frozenset("find what calculate compute evaluate determine give".split())
# The words that pick one solution of several by its order or size: a closed class of the
# language's comparison words, not a list of asks.
_PICKING = frozenset(
    """
    larger largest bigger biggest greater greatest smaller smallest lesser least lower lowest
    higher highest maximum minimum max min first second third last other closest nearest
    """.split()
)


@dataclass
class _Said:
    """What one clause says of the solution."""

    named: bool = False  # it names the solution: an unknown, "the root", "the answer"
    more: bool = False  # it says a word or a number beyond an ask
    made: bool = False  # it asks a value made from the unknowns: "x^2", "x^2 = ?"
    picked: bool = False  # it picks one solution by order: "the larger root"
    property: bool = False  # it names an operation or property: "the square of", "even"
    pronoun: bool = False  # "it": the solution for an operation ("square it"), no pick
    asked_side: bool = False  # it asks a side of the equation: "Find x - y."


def _statement(run: _Run) -> bool:
    return run.maths and _STATEMENT.search(run.text) is not None


def _said(clause: list[_Run], names: set[str], sides: set[str]) -> _Said:
    said = _Said()
    restated = False
    for run in clause:
        word = run.text.lower()
        if _statement(run):
            # The equation, or "x^2 = ?": a side left open asks the other.
            parts = re.split(r"=+", _compact(run.text))
            if len(parts) == 2 and any(part in {"", "?"} for part in parts):
                said.named = True
                said.made = said.made or next(p for p in parts if p not in {"", "?"}) not in names
        elif run.maths and word.isalpha() and len(word) == 1 and word not in names:
            said.more = said.more or word not in _ASKING  # "a root": an article
        elif run.maths:
            letters = {token.lower() for token in _TOKEN.findall(run.text) if token.isalpha()}
            if word in names:
                said.named = True
            elif _compact(run.text) in sides:
                restated = True
            elif letters & names and len(_PIECES.findall(run.text)) > 1:
                said.named = said.made = True  # "x^2", "2x + 1", "xy": a value made from them
            elif letters & names:
                said.named = True  # "x -" of "x-ray": a letter, no value made
            else:
                said.more = True  # a number: "in base 2", "greater than 2.5"
        elif word in _SOLUTION_WORDS:
            said.named = True
        else:
            said.pronoun = said.pronoun or word == "it"
            said.picked = said.picked or word in _PICKING
            said.property = said.property or word in _OF_THE_SOLUTION
            said.more = said.more or word not in _ASKING
    words = {run.text.lower() for run in clause}
    said.asked_side = restated and bool(words & _ASKS_A_VALUE)
    return said
