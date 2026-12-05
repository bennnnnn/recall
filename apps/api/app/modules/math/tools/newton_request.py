"""A Newton's-method request's own words: the start it names and its lead-in.

Read before the equation is extracted (``extractors.algebra``), so the extractor never
takes "starting at 3" or "use Newton's method on" for part of the equation.
"""

from __future__ import annotations

import re

from app.services.text.number_text import DECIMAL_LITERAL

_DEFAULT_NEWTON_GUESS = 1.0


def _whole_label(label: str) -> re.Pattern[str]:
    # A word edge is a word boundary: "near" is not inside "nonlinear" or "linear".
    start = r"\b" if label[0].isalnum() else ""
    end = r"\b" if label[-1].isalnum() else ""
    return re.compile(f"{start}{re.escape(label)}{end}")


# Tried in this order: the longer spelling of a cue before its shorter one.
_GUESS_LABELS = tuple(
    _whole_label(label)
    for label in (
        "starting at x0 =",
        "starting at x=",
        "starting at",
        "starting near",
        "initial guess of",
        "initial guess",
        "near x=",
        "near",
        "guess",
        "x0 =",
    )
)


def parse_newton_guess(cleaned: str) -> tuple[float, str]:
    """Return ``(guess, text_for_eq)`` after stripping a trailing guess clause."""
    guess = _DEFAULT_NEWTON_GUESS
    text_for_eq = cleaned
    lower = cleaned.lower()
    for label in _GUESS_LABELS:
        found = label.search(lower)
        if found is None:
            continue
        idx = found.start()
        m = DECIMAL_LITERAL.search(cleaned, found.end())
        if m:
            guess = float(m.group(0))
            # Guess clauses are almost always trailing — drop from the cue onward.
            text_for_eq = cleaned[:idx].rstrip()
            if text_for_eq.lower().endswith(" with"):
                text_for_eq = text_for_eq[: -len(" with")].rstrip()
            break
    return guess, text_for_eq


def strip_newton_leadin(text_for_eq: str) -> str:
    """Strip newton lead-in without poly regex — phrase prefixes only."""
    for prefix in (
        "please use newton's method to find the root of ",
        "please use newton's method for ",
        "please use newton's method on ",
        "use newton's method to find the root of ",
        "use newton's method for ",
        "use newton's method on ",
        "newton's method for ",
        "newton's method on ",
        "newton's method to find the root of ",
        "please numerically solve ",
        "please numerically approximate ",
        "numerically solve ",
        "numerically approximate ",
        "please find the root of ",
        "find the root of ",
    ):
        if text_for_eq.lower().startswith(prefix):
            return text_for_eq[len(prefix) :].strip()
    return text_for_eq
