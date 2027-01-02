"""Bind a requested substitution check to the one equation it checks.

Only the presentation request is removed. The ordinary extractor and solver
still have to read the equation and supply its checked substitution.
"""

from __future__ import annotations

import re
from typing import Literal

from app.core.readings import reading
from app.modules.math.match.arithmetic import bare_arithmetic_expr
from app.modules.math.match.chatter import without_chat_opener
from app.modules.math.match.stated import already_solved
from app.modules.math.solve.discrete import guess_variables
from app.modules.math.solve.extract_eq import free_standing_equation
from app.services.stem.question_parts import ordered_equations

_ACTION = r"(?:double[- ]check|check|verify|confirm|prove)"
_CHECK = re.compile(rf"\b{_ACTION}\b", re.I)
# A check can be coordinated with the solve verb or follow the equation.
_BEFORE = re.compile(rf"^(?:please\s+)?solve\s+and\s+{_ACTION}\b[\s:]+", re.I)
_SOLVE = re.compile(r"^(?:please\s+)?solve\b[\s:]+", re.I)
_GROUP_END = re.compile(
    rf"(?:\band\s+)?(?:then\s+)?\b{_ACTION}\s+"
    r"(?:(?:both|each|all)(?:\s+(?:answers?|solutions?|equations?|results?))?"
    r"|(?:the\s+)?(?:answers|solutions|results)|them)(?:\s+by\s+substitution)?[.?!]*$",
    re.I,
)
_SEPARATOR = re.compile(r"(?:[,;]\s*(?:and\s+)?|\s+and\s+|\.\s+|\n+)", re.I)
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
    return _equation_request(text, require_check=True)


@reading(declined=False)
def independent_calculation(text: str) -> bool:
    """A complete numeric calculation or a solve with its own single unknown.

    Shared digits do not bind two such questions together. An expression in
    a previously solved variable, a condition or an extra clause does.
    """
    if "=" in text:
        return text.count("=") == 1 and bool(_equation_request(text, require_check=False))
    return bare_arithmetic_expr(text) is not None


def _equation_request(text: str, *, require_check: bool) -> str | Literal[False] | None:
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
    if not check and (suffix.strip(".?") or (require_check and not coordinated)):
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


def checked_equations(text: str, *, limit: int) -> tuple[tuple[str, str], ...]:
    """Distribute one request to check a list only when every item is a
    complete single-variable problem. Return (label, question) pairs. A
    system or a student's proposed answers stay together.
    """
    count = text.count("=")
    if not 2 <= count <= limit or len(text) > 1000 or not _CHECK.search(text):
        return ()
    body, coordinated = _BEFORE.subn("", text.strip(), count=1)
    if not coordinated:
        ending = _GROUP_END.search(body)
        if not ending:
            return ()
        body = body[: ending.start()].rstrip(" \t\n,;.")
    labelled = ordered_equations(body)
    parts = labelled or tuple(("", part) for part in _SEPARATOR.split(body))
    if len(parts) != count:
        return ()
    variables: set[str] = set()
    questions: list[tuple[str, str]] = []
    linked = False
    for label, part in parts:
        original = _SOLVE.sub("", part.strip()).rstrip(".?")
        found = free_standing_equation(original)
        if not found or found[0].strip() or found[2]:
            return ()
        left, _, right = found[1].partition("=")
        if already_solved(left, right):
            return (("", text),)
        names = guess_variables(found[1])
        if len(names) != 1 or names[0] not in found[1]:
            linked = True
        variables.update(names)
        questions.append((label, f"Solve {original} and check"))
    # Separate instructions or labels can reuse a lone x. A shared
    # instruction with repeated unknowns can describe a system.
    separate = labelled or all(_SOLVE.match(part.strip()) for _, part in parts)
    if linked or (not separate and len(variables) != count):
        return (("", text),)
    return tuple(questions)
