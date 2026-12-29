"""Pure text-scanning primitives with no subject semantics.

None of these knows what a "kind" is or what a solver does — they answer
"is this phrase glued inside a longer word" and "does this look like an
equals-sign equation," nothing more. Math's extractor layer and physics's
extractor layer both lean on them heavily, so they live here rather than in
`app.modules.math`, which used to make physics import through math just to
reach a string scanner. See docs/SUBJECT_SEPARATION_TICKETS.md (S4).
"""

from __future__ import annotations

import re


def word_index(lower: str, phrase: str) -> int:
    """First index of ``phrase`` not glued inside a longer letter-run."""
    start = 0
    n = len(phrase)
    while True:
        idx = lower.find(phrase, start)
        if idx == -1:
            return -1
        before_ok = idx == 0 or not lower[idx - 1].isalpha()
        after = idx + n
        after_ok = after >= len(lower) or not lower[after].isalpha()
        if before_ok and after_ok:
            return idx
        start = idx + 1


def whole_word_index(lower: str, phrase: str, start: int = 0) -> int:
    """First index from ``start`` of ``phrase`` beside no letter and no digit: unlike
    ``word_index``, "2x" does not hold "x"."""
    size = len(phrase)
    while True:
        index = lower.find(phrase, start)
        if index == -1:
            return -1
        after = index + size
        if not (index and lower[index - 1].isalnum()) and not lower[after : after + 1].isalnum():
            return index
        start = index + 1


def has_any_word(lower: str, words: tuple[str, ...]) -> bool:
    """True when any of ``words`` appears as a whole word (``word_index``)."""
    return any(word_index(lower, word) != -1 for word in words)


def parens_balanced(text: str) -> bool:
    """Every ``)`` closes an earlier ``(`` and none is left open."""
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def has_equation(text: str) -> bool:
    eq = text.find("=")
    if eq <= 0 or eq >= len(text) - 1:
        return False
    if text[eq + 1 : eq + 2] == "=":
        return False
    lhs, rhs = text[:eq].strip(), text[eq + 1 :].strip()
    return bool(lhs and rhs and any(c.isalnum() for c in lhs) and any(c.isalnum() for c in rhs))


def after_spaces(text: str, index: int) -> int:
    """The first index at or after ``index`` that is not whitespace (``\\s``), in one pass.

    A pattern matched at a position never starts with ``\\s*`` or ``\\s+``: it is matched here
    instead, so no run of spaces is read again from each of its starts (CodeQL
    py/polynomial-redos).
    """
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    return index


class NextMatch:
    """A pattern's first match in one text from a position on, for a reader that asks it of
    positions that only move forward: one search, kept until a position passes the match it
    found. Each ask is ``pattern.search(text, at)``; asked in order, together they read the
    text once, where a fresh search from each position read to its end every time."""

    def __init__(self, pattern: re.Pattern[str], text: str) -> None:
        self._pattern = pattern
        self._text = text
        self._searched = -1
        self._found: re.Match[str] | None = None

    def from_(self, at: int) -> re.Match[str] | None:
        found = self._found
        if not (0 <= self._searched <= at and (found is None or found.start() >= at)):
            found = self._found = self._pattern.search(self._text, at)
            self._searched = at
        return found
