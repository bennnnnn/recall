"""Bind a requested substitution check to the one equation it checks.

Only the presentation request is removed. The ordinary extractor and solver
still have to read the equation and supply its checked substitution.
"""

from __future__ import annotations

import re
from typing import Literal

from app.core.readings import reading
from app.modules.math.match.chatter import without_chat_opener
from app.modules.math.solve.discrete import guess_variables
from app.modules.math.solve.extract_eq import free_standing_equation

_ACTION = r"(?:double[- ]check|check|verify|confirm|prove)"
_CHECK = re.compile(rf"\b{_ACTION}\b", re.I)
# A check can be coordinated with the solve verb or follow the equation.
_BEFORE = re.compile(rf"^(?:please\s+)?solve\s+and\s+{_ACTION}\s+", re.I)
_TARGET = re.compile(r"for\s+([a-z])\s*:?", re.I)
# "Solve 3x = 9 for x and check": the unknown named after the equation stays in the question.
_FOR_UNKNOWN = re.compile(r"\s*,?\s*for\s+([a-z])(?![\w^²³])", re.I)
# What may still name something else to check: a number, a symbol or a letter on its own.
_NAMES_A_VALUE = re.compile(r"(?!a\s)[^\W\d_](?<![^\W_]{2})(?![^\W_])|[^\sA-Za-z,.;:?!'\u2019-]")
_AFTER = re.compile(
    rf"[\s,.;:]*(?:(?:and\s+)?then\s+|and\s+)?(?:please\s+)?{_ACTION}\b"
    r"(?:\s+(?:it|them|(?:the\s+value\s+of\s+)?(?P<letter>[a-z])"
    r"|(?:(?:your|the|both|each|all|every)\s+)?(?:answers?|solutions?|results?|roots?)))?"
    r"(?:\s+by\s+(?:substitution|(?:plugging|substituting)\s+"
    r"(?:it|them|the\s+answer)\s+back(?:\s+in)?))?"
    r"(?:\s+in\s+the\s+original\s+equation)?"
    r"(?:[\s,]+(?:please|too|as\s+well|for\s+me|thanks|thank\s+you))*[.?!]*",
    re.I,
)


@reading()
def equation_check_request(text: str) -> str | Literal[False] | None:
    """The original solve request without its check, False for an unconsumed check,
    None when this grammar cannot account for the request."""
    if len(text) > 1000 or text.count("=") != 1 or not _CHECK.search(text):
        return None
    question = without_chat_opener(" ".join(text.split()))
    question, coordinated = _BEFORE.subn("", question, count=1)
    found = free_standing_equation(question)
    if not found:
        return None
    prefix, equation, suffix = found
    solve_for = _TARGET.fullmatch(prefix.strip())
    if prefix.strip() and not solve_for:
        return None
    named = _FOR_UNKNOWN.match(suffix)
    if named:
        suffix = suffix[named.end() :]
    check = _AFTER.fullmatch(suffix)
    if not check and not (coordinated and not suffix.strip(".?")):
        # A short remainder can still be a different calculation (check x²),
        # even when it has no prose for the ordinary leftover-word guard, which
        # reads a remainder of words alone.
        other = _CHECK.search(suffix) and _NAMES_A_VALUE.search(suffix)
        return False if other else None
    names = guess_variables(equation)
    if len(names) != 1 or names[0] not in equation:
        return None
    targets = [
        solve_for[1] if solve_for else None,
        named[1] if named else None,
        check["letter"] if check else None,
    ]
    if any(target is not None and target != names[0] for target in targets):
        return False
    # The walker normalizes notation. Only remove a literal suffix from the
    # original so powers, delimiters and signs survive unchanged.
    if not question.endswith(suffix):
        return None
    return question.removesuffix(suffix).rstrip()
