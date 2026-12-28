"""What a reader left out of the maths it read: a factorial, a closing percent, a stacked row.

Such a reading is not answered: the model works the whole question instead."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from app.modules.math.function_names import GREEK_NAMES, MATH_FUNCTION_NAMES
from app.modules.math.schemas import MathIntent
from app.modules.math.tools.request_text import CLOSING_BANG
from app.services.solving import SolveServiceError

WORD = re.compile(r"(?<![A-Za-z\\])[A-Za-z]{2,}+")
WRITTEN_MATHS = re.compile(r"\$([^$]+)\$")
LONE_LETTER = re.compile(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])")

# ``$(2^{3})!$``, ``$\\sin(30)!$``, ``$3!!$``: a factorial of a value, or two of them.
_FACTORIAL = re.compile(r"(?:[\d)}\]]|(?<![A-Za-z])[A-Za-z])[ \t]*!(?!=)")
# ``mean(2,4!)``, ``2x = 3! + 1``: more of the maths follows it, so it ends no sentence.
_INNER_FACTORIAL = re.compile(r"\d[ \t]*![ \t]*[-,)\]}\\+*/^<>\u2212\u00d7\u00f7\u00b7]|\d![ \t]*=")
_LAST_FACTORIAL = re.compile(r"\d[ \t]*!\s*[?.]?\s*$")
# 5!! is 15, or (5!)!; "chosen from 5!!" is said with feeling.
_TWO_FACTORIALS = re.compile(
    r"(?:^|[$=:]|\b(?:is|of|find|evaluate|compute|calculate|simplify))\s*\d+[ \t]*!!", re.I
)
_VALUE_FACTORIAL = re.compile(r"(?:[)}\]|]|\\r(?:floor|ceil|vert)|!)\s*!")


_SAID_FACTORIAL = re.compile(r"\d\s+factorial\b|\bfactorial\s+of\s+\d", re.IGNORECASE)


def factorial_dropped(text: str, intent: MathIntent) -> bool:
    """A formula's ``!`` on a whole value, left out of the reading: ``$(2^{3})!$`` was 8."""
    read = f"{intent.expr or ''}{intent.lhs or ''}{intent.rhs or ''}"
    if kept := read.count("!") + read.count("factorial("):
        return len(_FACTORIAL.findall(text)) > kept  # ``10!/8!`` was read without its last one
    if intent.kind != "combinatorics" and _SAID_FACTORIAL.search(text):
        return True  # "50% of 5 factorial" was 2.5
    if intent.kind == "combinatorics":
        from app.modules.math.calculator.call_company import without_quoted_formula

        text = without_quoted_formula(text)
        if _TWO_FACTORIALS.search(text):
            return True
    # ``2^3!`` is 64; in words a closing ! is the sentence's.
    if intent.kind == "arithmetic" and not WORD.search(text) and _LAST_FACTORIAL.search(text):
        return True
    formulas = WRITTEN_MATHS.findall(text)
    if any(map(_VALUE_FACTORIAL.search, formulas)):
        return True
    if intent.kind != "combinatorics" and (
        _INNER_FACTORIAL.search(text) or any(map(_FACTORIAL.search, formulas))
    ):
        return True  # "the totient of $5!$" was the totient of 5
    asked_in_words = WORD.search(text) is not None
    return any(
        _bracket_of_maths(
            text,
            closed.start(),
            said=asked_in_words and CLOSING_BANG.match(text, closed.end()) is not None,
        )
        for closed in _BRACKET_FACTORIAL.finditer(text)
    )


_BRACKET_FACTORIAL = re.compile(r"\)[ \t]*!")
_WORKED_OUT = re.compile(r"[\d)]\s*[-+*/^\u00d7\u00f7]")
_LONGEST_BRACKET = 200


def _bracket_of_maths(text: str, at: int, *, said: bool) -> bool:
    """The bracket closed at ``at`` holds a sum, not words: ``(sin(90°)+2)!`` was 3, and
    "Solve x + 2 = 5 (question 3)!" is said with feeling. Where the ``!`` ends what was
    ``said``, only a sum of numbers has a factorial: (2+3)!, not f(3)!, (x+2)(x+3)! or /(2)!"""
    depth = 0
    for index in range(at, max(-1, at - _LONGEST_BRACKET), -1):
        depth += (text[index] == ")") - (text[index] == "(")
        if depth == 0:
            inside = text[index + 1 : at]
            words = {word.lower() for word in WORD.findall(inside)} - MATH_FUNCTION_NAMES - {"pi"}
            if words or "," in inside:  # a point or a list has no factorial
                return False
            if said and (text[index - 1 : index].isalpha() or LONE_LETTER.search(inside)):
                return False
            if said and not _WORKED_OUT.search(inside):
                return False
            return any(character.isdigit() for character in inside)
    return False


# The equation readers drop a percent: ``x+y=50%`` was solved as ``x+y=50``, ``50%x = 1`` as
# x = 1 and "20% of 50 + x = 30" as x = -20. One is part of the sum unless words go on after it
# ("0.75x = 30 after 25% off", "20% a year") or its sentence ends there.
_PERCENT = r"\d ?\\?%"
_CLOSERS = r"[ )}\]$]"
# Of any language's words; a Greek letter is one of the sum (``20%\u03c0r``).
_LETTER = r"[^\W\d_\u0370-\u03ff]"
# A few letters multiplied, not a word: ``50% xy``. ("by" is one.)
_PRODUCT = rf"(?!by\b)[a-cu-zA-CU-Z]{{2,3}}(?!{_LETTER})"
_WORDS_GO_ON = (
    rf"[-(/]?(?!{_PRODUCT}){_LETTER}{{2}}|{_LETTER}(?:\.| {_LETTER}{{2}})|[.,;:?!\"'\n]|\Z"
)
DROPPED_PERCENT = re.compile(
    rf"[=<>≤≥](?:\\[A-Za-z]++|(?!{_LETTER}{{2}}|\. |\\[A-Za-z])[^=<>≤≥,;$\n]){{0,60}}{_PERCENT}"
    rf"|{_PERCENT}(?={_LETTER})|{_PERCENT}{_CLOSERS}{{0,3}}(?!{_CLOSERS}|{_WORDS_GO_ON})"
    rf"|{_PERCENT} of \d[\d.]*+ ?[-+*/=]"
)


_ALONE = re.compile(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])")


def stacked_row_lost(text: str, intent: MathIntent) -> bool:
    """Equations stacked on the keypad and not read row for row: ``x+1=2`` over ``2x=6`` was
    answered x = 1, a row left empty dropped the rest, and two systems were solved as one."""
    stacked = text.partition(r"\begin{cases}")[2].partition(r"\end{cases}")[0]
    if not stacked or "&" in stacked:  # with a ``&``, a function in pieces
        return False
    rows = text.count(r"\\") + 1
    read = len(intent.system_equations or ()) if intent.kind == "system" else 0
    if intent.kind == "graph_pair" and "=" not in f"{intent.expr}{intent.expr2}":
        read = 2  # each a curve of x; ``x+y=5`` is not one
    if text.count(r"\begin{cases}") > 1 or read != rows:
        return True
    equations = intent.system_equations
    # Nor may it hold more: "I need to graph this" after it was read as ``x-y = 1 I``.
    taken = repr(equations)
    typed = _characters(stacked)
    return bool(equations) and bool(
        typed - _characters(taken) or set(_ALONE.findall(taken)) - typed.keys()
    )


# ``\\alpha`` is an unknown, by the name the reader gives it.
_GREEK = re.compile(rf"\\(?:var)?({'|'.join(GREEK_NAMES)})(?![A-Za-z])")
_NAMED = re.compile(r"\\[A-Za-z]+|" + "|".join((*sorted(MATH_FUNCTION_NAMES, key=len)[::-1], "pi")))


def _characters(maths: str) -> Counter[str]:
    """Each letter and digit but a function's name: ``x:y=2:3`` was read as ``y=2``, and the pair
    solved with the rest of the row gone."""
    # ``x²`` is read as ``x**2``.
    named = _GREEK.sub(r"\1", unicodedata.normalize("NFKC", maths))
    return Counter(character for character in _NAMED.sub(" ", named) if character.isalnum())


# ``3x = 1 mod 7`` asks for x, not for 1 mod 7; ``x = 17 mod 5`` asks for the remainder.
_CONGRUENCE = re.compile(
    r"(?:\d[ \t]*[a-z]|[a-z][ \t]*(?:[-+][ \t]*\d+|\^\{?\d+\}?|[\u00b2\u00b3]))"
    r"[ \t]*(?:=|\u2261|\\equiv)"
)


def more_than_the_remainder(text: str, intent: MathIntent) -> bool:
    """``$5(1\\bmod 3)$`` was answered 1: a formula that comes to another number than its mod."""
    if intent.numtheory_op != "mod" or intent.numtheory_a is None or not intent.numtheory_b:
        return False
    if _CONGRUENCE.search(text):
        return True
    from app.modules.math.calculator.reader import read_expression

    power = intent.numtheory_exponent
    remainder = pow(intent.numtheory_a, 1 if power is None else power, abs(intent.numtheory_b))
    for formula in WRITTEN_MATHS.findall(text):
        if r"\bmod" not in formula:
            continue
        try:
            value = read_expression(formula).value
        except SolveServiceError:
            return False
        return bool(value.is_number and value != remainder)
    return False
