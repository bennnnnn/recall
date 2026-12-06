# ruff: noqa: RUF001, RUF003 -- the module reads × and − as questions write them.
"""What a question says of its own numbers: the value it takes for π, and the results of the
working it writes out itself.

A question may state the approximation it works with ("Use π = 22/7", "A = pi r^2 = 3.14 x
25"): its working is right on that value, and the check holds it to that, never to π. "Use π
= 22/7" got "Check this step: π = 3.14, not 22/7" under the right 385 cm³ (lena#33-34), and
"3.14 x 25 = 78.5" was "corrected" to 78.54 under a reply that called the student's work
right (ravi#20, STEM round, 2026-12-06).

A check-my-work question writes its own working, and the numbers that working reaches are
results, rounded as a student rounds them, not givens exact as written: "v = sqrt(80 x 9.8 x
tan20) = sqrt(285.4) = 16.9 m/s" held √285.4 to the exact √285.36 and got "Check this step:
v = √285.4 does not follow" under "Correct!" (kofi#30). A number after an "=" whose side
before it works something out (an operation, a root, a function) is such a result; a value
named ("m = 10 kg", "π = 22/7") is a given.

Pure: text in, values out.
"""

from __future__ import annotations

import math
import re
from itertools import pairwise

from app.modules.chat.worked.tex_arithmetic import evaluate

# How near π a question's number must be to be its approximation of π: 22/7 is 0.04% off,
# 3.14 0.05%, 3.1 (1.3%) is too coarse to be one.
_PI_REACH = 0.001
# A fraction ("22/7", "\\frac{22}{7}") or a decimal of the question.
_FRACTION = re.compile(
    r"(?<![\d.])(\d+)\s*/\s*(\d+)(?!\d|\.\d)|\\frac\s*\{\s*(\d+)\s*\}\s*\{\s*(\d+)\s*\}"
)
_DECIMAL = re.compile(r"(?<![\d.])(\d+\.\d+)(?!\d|\.\d)")
# Where a statement of a question ends: a line, a clause, a sentence.
_CLAUSE = re.compile(r"\n|[;,](?=\s)|\.(?=\s|$)|:(?=\s)|\?")
_RELATION = re.compile(r"≈|~=|=")
# A side that works something out: an operation between numbers, a power, a root, a function.
_WORKS = re.compile(
    r"[\d)²³]\s*(?:[x×*/^+−-]|\\times|\\cdot)\s*[\d(.\\]|\^|√|\\sqrt|\\frac|"
    r"\b(?:sqrt|sin|cos|tan|log|ln)\b",
    re.IGNORECASE,
)
# How near π a value the working states for it may be: a rounding chain's slack.
_PI_SLACK = 0.01
# A number of the working, never a unit's digit ("cm3").
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:e[-+]?\d+)?(?!\d)")


def stated_pi(question: str) -> float | None:
    """The question's own approximation of π (22/7, 3.14, 3.142), when it writes one."""
    found: set[float] = set()
    for match in _FRACTION.finditer(question):
        top, bottom = match.group(1) or match.group(3), match.group(2) or match.group(4)
        if int(bottom):
            found.add(int(top) / int(bottom))
    found.update(float(number) for number in _DECIMAL.findall(question))
    near = {value for value in found if abs(value - math.pi) <= _PI_REACH * math.pi}
    return near.pop() if len(near) == 1 else None


def states_pi(left: str | None, right: str) -> bool:
    """ "π = 22/7", "π ≈ 3.14": the value the working takes for π, a given, never arithmetic
    (lena#33: "Check this step: π = 3.14, not 22/7" under "Use π = 22/7"); one within a
    rounding chain's slack of π."""
    value = evaluate(right)
    return left == "pi" and value is not None and abs(value - math.pi) <= _PI_SLACK * math.pi


def worked_results(question: str) -> frozenset[str]:
    """Each number the question's own working reaches (the module docstring), as written."""
    found: set[str] = set()
    for clause in _CLAUSE.split(question):
        sides = _RELATION.split(clause)
        for before, after in pairwise(sides):
            if _WORKS.search(before):
                found.update(_NUMBER.findall(after))
    pi = stated_pi(question)
    return frozenset(number for number in found if pi is None or not _is(number, pi))


def _is(number: str, value: float) -> bool:
    return math.isclose(float(number), value, rel_tol=1e-9)


def question_decimals(question: str) -> set[str]:
    """The decimals the question writes, each a given exact as written, but a result its own
    working reaches (``worked_results``)."""
    return set(_GIVEN_DECIMAL.findall(question)) - worked_results(question)


# A decimal as the question writes it.
_GIVEN_DECIMAL = re.compile(r"(?<![\d.])\d+\.\d+(?![\d])")


def key_of(written: str) -> str:
    """A plain number as a key: "50.560", "(50.56)" and "5.056e1" are one number."""
    try:
        return repr(float(written.strip("()")))
    except ValueError:
        return written


def question_numbers(question: str) -> frozenset[str]:
    """The question's numbers as keys: each is a given, exact as written, but a result its own
    working reaches (``worked_results``), which stands for its rounding."""
    found: set[str] = set()
    for match in _QUESTION_NUMBER.finditer(question):
        found.add(key_of(match.group(1)))
        if match.group(2):
            power = match.group(2).translate(_SUPERSCRIPT_DIGITS)
            if re.fullmatch(r"-?\d+", power):
                found.add(key_of(f"{match.group(1)}e{int(power)}"))
    return frozenset(found - {key_of(number) for number in worked_results(question)})


_QUESTION_NUMBER = re.compile(
    r"(?<![\d.])(\d+(?:\.\d+)?)(?:\s*[×x*]\s*10\s*\^?\s*([⁻\-−]?\d+|[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+))?"
)
_SUPERSCRIPT_DIGITS = str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹−", "-0123456789-")
