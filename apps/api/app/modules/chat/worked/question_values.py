# ruff: noqa: RUF001, RUF003 -- the module reads × and − as questions write them.
"""What a question says of its own numbers: the value it takes for π, and the results of the
working it writes out itself.

A question may state the approximation it works with, by name or by working with it ("Use π =
22/7", "A = pi r^2 = 3.14 x 25"): its working is right on that value, and the check holds it to that, never to π. "Use π
= 22/7" got "Check this step: π = 3.14, not 22/7" under the right 385 cm³ (lena#33-34), and
"3.14 x 25 = 78.5" was "corrected" to 78.54 under a reply that called the student's work
right (ravi#20, STEM round, 2026-12-06).

A check-my-work question writes its own working, and the numbers that working reaches are
results, rounded as a student rounds them, not givens exact as written: "v = sqrt(80 x 9.8 x
tan20) = sqrt(285.4) = 16.9 m/s" held √285.4 to the exact √285.36 and got "Check this step:
v = √285.4 does not follow" under "Correct!" (kofi#30). A number after an "=" whose side
before it works something out of numbers alone (an operation, a root, a function) is such a
result; a value named ("m = 10 kg", "π = 22/7") and an equation's sides ("c^2", "mc^2") are
givens.

Pure: text in, values out.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from itertools import pairwise

from app.services.stem.stated_pi import stated_pi as stated_value_of_pi

# How near π a number the question's own working multiplies by must be to be its π: 22/7 is
# 0.04% off, 3.14 0.05%, 3.1 (1.3%) is too coarse to be one.
_PI_REACH = 0.001
# A number the working multiplies by: "3.14 x 25", "2 × 3.14 × sqrt(…)", "\frac{22}{7} \times".
_TIMES = r"(?:[x×*·⋅]|\\times|\\cdot)"
_FACTOR_VALUE = r"(\d+\.\d+|\d+\s*/\s*\d+|\\frac\s*\{\s*\d+\s*\}\s*\{\s*\d+\s*\})"
_FACTOR = re.compile(
    # Blanks around a bracket read once, whole (two runs side by side split a long one every
    # way: quadratic, the regex scan of 2026-12-14).
    rf"(?<![\w.]){_FACTOR_VALUE}(?!\d|\.\d)\s*+\)?\s*{_TIMES}|{_TIMES}\s*+\(?\s*{_FACTOR_VALUE}"
    r"(?!\d|\.\d)"
)
_FRACTION = re.compile(r"(\d+)\s*/\s*(\d+)|\\frac\s*\{\s*(\d+)\s*\}\s*\{\s*(\d+)\s*\}")
# Where a statement of a question ends: a line, a clause, a sentence, or a word that starts
# the givens of an equation ("a^2 + b^2 = c^2 with a = 3.6 cm", review of #2896).
_CLAUSE = re.compile(
    r"\n|[;,](?=\s)|\.(?=\s|$)|:(?=\s)|\?|\b(?:with|where|given|when|if|and|for)\b",
    re.IGNORECASE,
)
_RELATION = re.compile(r"≈|~=|=")
# A side that works something out: an operation between numbers, a power, a root, a function.
_WORKS = re.compile(
    r"[\d)²³]\s*(?:[x×*·⋅/^+−-]|\\times|\\cdot)\s*[\d(.\\]|\^|√|\\sqrt|\\frac|"
    r"\b(?:sqrt|sin|cos|tan|log|ln)",
    re.IGNORECASE,
)
# What a side of numbers alone may still write: operators and functions, a times "x" between
# numbers, π and degrees. Any other letter is a quantity's name, and the side states, never
# works out ("c^2", "mc^2", "volume/mass").
_NUMERIC_WORDS = re.compile(
    r"\\(?:times|cdot|sqrt|frac|left|right|pi|circ)|\b(?:sqrt|sin|cos|tan|log|ln)|"
    r"(?<=[\d)\s])x(?=[\s\d(])|\bpi\b|π|°|[⁰¹²³⁴-⁹⁻]",
    re.IGNORECASE,
)
_LETTER = re.compile(r"[^\W\d_]")
_NAMES_PI = re.compile(r"π|\\pi\b|\bpi\b", re.IGNORECASE)
# A number of the working, never a unit's digit ("cm3").
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:e[-+]?\d+)?(?!\d)")


def stated_pi(question: str) -> float | None:
    """The question's own value of π: one it states by name ("Use π = 22/7", "take 3.14 for
    π", ``services.stem.stated_pi``), or one its own working multiplies by
    ("A = pi r^2 = 3.14 x 25", "T = 2 x 3.14 x sqrt(1.5/9.8)"). A 3.14 the question only
    gives ("a radius of 3.14 cm", "3.14 rad") is no π (review of #2896)."""
    told = stated_value_of_pi(question)
    # Only a statement that names π: "Take 3.14 m as the circumference" tells no π for the
    # working's every line (review of #2896).
    if told is not None and _NAMES_PI.search(question[told.start : told.end]):
        return float(told.value) if told.value is not None else None
    found = {
        value
        for clause in _CLAUSE.split(question)
        for side in _RELATION.split(clause)
        if _works(side)
        for match in _FACTOR.finditer(side)
        if (value := _value(match.group(1) or match.group(2))) is not None
        and abs(value - math.pi) <= _PI_REACH * math.pi
    }
    return found.pop() if len(found) == 1 else None


def _value(written: str) -> float | None:
    fraction = _FRACTION.fullmatch(written.strip())
    if fraction is None:
        return float(written)
    top, bottom = fraction.group(1) or fraction.group(3), fraction.group(2) or fraction.group(4)
    return int(top) / int(bottom) if int(bottom) else None


def _works(side: str) -> bool:
    """The side works something out of numbers alone (``_WORKS``, ``_NUMERIC_WORDS``)."""
    return bool(_WORKS.search(side)) and not _LETTER.search(_NUMERIC_WORDS.sub(" ", side))


def worked_results(question: str) -> frozenset[str]:
    """Each number the question's own working reaches (the module docstring), as written."""
    found: Counter[str] = Counter()
    for clause in _CLAUSE.split(question):
        sides = _RELATION.split(clause)
        for before, after in pairwise(sides):
            if _works(before):
                found.update(_NUMBER.findall(_leading_working(after)))
    # A number the question also writes elsewhere is a given there ("…, a = 24.5/2.5 = 9.8"
    # after "F = 2.5 x 9.8": the 9.8 is g; review of #2896).
    written = Counter(_NUMBER.findall(question))
    pi = stated_pi(question)
    return frozenset(
        number
        for number, times in found.items()
        if written[number] <= times and (pi is None or not _is(number, pi))
    )


def _leading_working(side: str) -> str:
    """The side up to its first word: "24.5 N at an angle of 30.5°" works out only 24.5, and
    "sqrt(285.4)" all of it (review of #2896)."""
    bare = _NUMERIC_WORDS.sub(lambda match: " " * len(match.group()), side)
    letter = _LETTER.search(bare)
    return side if letter is None else side[: letter.start()]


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
