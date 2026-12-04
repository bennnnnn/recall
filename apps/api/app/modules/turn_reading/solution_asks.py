"""Whether a solve's message asks for its unknowns as they are, or for anything else of them.

A solve's card is the unknowns' values. Any other ask about them is a different answer: a
value made from them ("Solve 2x+1=7. What is x squared?" had x = 3 as its checked card over
working that ended at x² = 9), one solution picked from several ("the larger root of
x^2 - 5x + 6 = 0", "Which root is larger?"), or a property ("Is x even?"). The asks are not
listed: the message's words about the solution (its unknown letters, an expression of them,
or "the root", "the answer", "the value") are read clause by clause, by what stands next to
them: a value made of them in a clause that asks for a value, a comparison word that picks
one, or an operation or property said of them after the equation makes the reading decline.
The model's own card then stands (live STEM test, 2026-12-03; review of #2779).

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
# A value made by negating the unknown: "-x".
_NEGATED = re.compile(r"\s*[-\u2212]\s*[A-Za-z]")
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
    """A side written one way: no spaces, no exponent braces or "*", one minus sign
    ("x^{2}-5x" is "x^2-5x", as the reading writes it)."""
    text = re.sub(r"[\s*]+", "", text.replace("\u2212", "-").replace("²", "^2"))
    return re.sub(r"\^\{([^{}]*)\}", r"^\1", text).lower()


def _sides(runs: list[_Run]) -> set[str]:
    """Each side of each equation in the message, written compactly."""
    sides: set[str] = set()
    for run in runs:
        if run.maths and _STATEMENT.search(run.text):
            sides.update(part for part in _STATEMENT.split(_compact(run.text)) if part)
    return sides


def _clauses(runs: list[_Run]) -> list[list[_Run]]:
    """The clauses, cut at punctuation and at "and"/"then", where the planner cuts too
    ("Solve 2x+1=7 and square the answer")."""
    clauses: list[list[_Run]] = [[]]
    for run in runs:
        if not run.maths and (run.text in _CLAUSE_ENDS or run.text.lower() in _JOINS):
            clauses.append([])
        else:
            clauses[-1].append(run)
    return clauses


def asks_more_than_the_unknowns(
    text: str, unknowns: set[str], own: tuple[str, ...] = (), *, picks: bool = True
) -> bool:
    """``text`` asks something of its equation's solution other than the solution: a value
    made from the unknowns in a clause that asks for one ("Solve 2x+1=7 and find x^2"), one
    solution picked by a comparison word beside it ("the larger root of", "for the larger
    x"), or, in a clause after the equation, an operation or property said of it ("Square
    the answer.", "Is x even?"). ``own``: the reading's sides, as the text writes them.
    ``picks=False`` leaves a pick out: whether anything is asked of the solution beyond
    which one it is."""
    names = {unknown.lower() for unknown in unknowns}
    runs = _runs(_ASIDE.sub(" ", text), names)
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
        if said.made or (picks and said.named and said.picked):
            return True
        if index > asked_at and (
            said.asked_side or ((said.named or said.pronoun) and said.property)
        ):
            return True
    return False


# Where the planner cuts a message into requests, and a clause ends here too.
_JOINS = frozenset({"and", "then"})
# A bracket holding a word ("(3 marks)", "(show working)") is an aside, never maths.
_ASIDE = re.compile(r"\((?=[^()]*?[A-Za-z]{2})[^()]*+\)")
# The words that keep a word from being said of the solution: "using inverse operations",
# "with the sign of x" name a method, not a property.
_METHOD = frozenset({"using", "with", "by", "via"})
# Words that may stand between a picking word and the solution it picks: "the larger of the
# two roots".
_BETWEEN = frozenset({"of", "the", "two", "real", "possible", "value", "values"})
# The verbs that ask for a value: a side of the equation asked by one is asked, not restated
# ("Solve x+y=5, x-y=1. Find x - y."; "by factoring x^2 - 9" restates it).
_ASKS_A_VALUE = frozenset("find what calculate compute evaluate determine give".split())
# The words that pick one solution of several by its order or size: a closed class of the
# language's comparison words, not a list of asks.
# The verbs of an operation done to the solution ("Add 3 to the answer"); a method's
# "-ing" ("by subtracting 2x") is no ask of it.
_OPERATIONS = frozenset("add subtract multiply divide increase decrease".split())
# Words that order the solutions, not pick one: "Write the smaller root first".
_ORDER = frozenset({"first", "last", "then"})
_PICKING = frozenset(
    """
    larger largest bigger biggest greater greatest smaller smallest lesser least lower lowest
    higher highest maximum minimum max min first second third last other closest nearest
    1st 2nd positive negative
    """.split()
)


@dataclass
class _Said:
    """What one clause says of the solution."""

    named: bool = False  # it names the solution: an unknown, "the root", "the answer"
    made: bool = False  # it asks a value made from the unknowns: "x^2", "x^2 = ?"
    picked: bool = False  # it picks one solution by order: "the larger root"
    property: bool = False  # it names an operation or property: "the square of", "even"
    pronoun: bool = False  # "it": the solution for an operation ("square it"), no pick
    asked_side: bool = False  # it asks a side of the equation: "Find x - y."


def _statement(run: _Run) -> bool:
    return run.maths and _STATEMENT.search(run.text) is not None


def _said(clause: list[_Run], names: set[str], sides: set[str]) -> _Said:
    said = _Said()
    restated = method = False
    # A value made from the unknowns counts only in a clause that asks for one ("Find 2x +
    # 1", "What is -x?"): "Why do I divide 3x by 3?" and "Move 4x to the left" are the
    # student's own working (review of #2779, fifth pass).
    asking = bool({run.text.lower() for run in clause} & _ASKS_A_VALUE)
    for run in clause:
        word = run.text.lower()
        # "by subtracting 2x", "by factorising into (x-2)(x-3)": a method's terms, no ask.
        method = method or word in _METHOD
        if _statement(run):
            # The equation, or "x^2 = ?": a side left open asks the other.
            parts = re.split(r"=+", _compact(run.text))
            if len(parts) == 2 and any(part in {"", "?"} for part in parts):
                said.named = True
                asked = next((part for part in parts if part not in {"", "?"}), None)
                said.made = said.made or (asked is not None and asked not in names)
        elif run.maths and word.isalpha() and len(word) == 1 and word not in names:
            continue  # "a root": an article, no unknown
        elif run.maths:
            letters = {token.lower() for token in _TOKEN.findall(run.text) if token.isalpha()}
            if word in names:
                said.named = True
            elif _compact(run.text) in sides:
                restated = True
            elif letters & names and _NEGATED.match(run.text):
                said.named = True  # "-x": a value made from it
                said.made = said.made or asking
            elif letters <= names and not re.search(r"[\d^²³√+*/=-]", run.text):
                said.named = True  # "( x , y )": the unknowns themselves
            elif letters & names and len(_PIECES.findall(run.text)) > 1 and not method:
                said.named = True  # "x^2", "2x + 1": a value made from them
                said.made = said.made or asking
            elif letters & names:
                said.named = True  # "x -" of "x-ray": a letter, no value made
        elif word in _SOLUTION_WORDS:
            said.named = True
        else:
            said.pronoun = said.pronoun or word == "it"
    words = {run.text.lower() for run in clause}
    said.asked_side = restated and bool(words & _ASKS_A_VALUE)
    said.picked, said.property = _said_of_the_solution(clause, names)
    return said


def _said_of_the_solution(clause: list[_Run], names: set[str]) -> tuple[bool, bool]:
    """Whether the clause picks a solution by order, and whether it says an operation or a
    property of it: the word must stand by the solution ("the larger root", "which root is
    larger", "the square of x", "square it"), or an operation's verb must take it ("Add 3 to
    the answer"), never an adverb or a method ("first isolating x", "from smallest to
    largest", "using inverse operations"). "It" is the solution only after an operation
    ("square it"): in "Is it a difference of squares?" it is the equation (review of #2816).
    A pick followed by an order ("Write the smaller root first") orders both roots."""
    words = [run.text.lower() for run in clause]
    operated = [w in _OF_THE_SOLUTION or w in _OPERATIONS for w in words]

    def solution(at: int) -> bool:
        word = words[at]
        if word == "it":
            return any(operated[:at])
        return word in names or word in _SOLUTION_WORDS

    picked = said_of = False
    for index, word in enumerate(words):
        following = range(index + 1, min(len(words), index + 5))
        after = [at for at in following if words[at] not in _BETWEEN][:1]
        before = range(max(0, index - 3), index)
        near = bool(after and solution(after[0])) or (
            any(solution(at) for at in before)
            and bool({"is", "are"} & {words[at] for at in before})
        )
        ordered = bool(_ORDER & set(words[index + 1 :]))
        if word in _PICKING and near and not ordered:
            picked = True
        method = _METHOD & set(words[max(0, index - 2) : index])
        if word in _OF_THE_SOLUTION and not method:
            # "x squared", "x in base 2", "is x even": the solution just before it too.
            said_of = said_of or near or any(solution(at) for at in before)
        if word in _OPERATIONS and not method:
            # "Add 3 to the answer", "Multiply the answer by 4": the verb's object.
            said_of = said_of or any(solution(at) for at in range(index + 1, len(words)))
    return picked, said_of
