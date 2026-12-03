# ruff: noqa: RUF001, RUF002, RUF003 -- the module reads the minus sign as a reply writes it.
"""The closing line says the cards' values, never other ones.

A reply ends with one line that sums up its answer (the owner keeps it, 2026-11-12). Now and
then that line says a card's value wrong: a midpoint carded as ``x_m = 1, y_m = -1``, worked
to ``-2/2`` in its own lines, closed with "the midpoint of the segment AB is **(1, −5)**"
(maths round, 2026-12-02), the y of B where the midpoint's belonged. The student reads two
answers, one of them wrong.

The cards are final when this runs (the working check held each to its own working, the
server's to its solve), so a closing line that restates one differently is put right to
it, in two shapes only:

a point or a list in brackets, set in bold as the line's answer ("is **(1, −5)**"), with as
many numbers as one card's values, equal to them in all but one place, where neither the
card's own bracket nor this one is written anywhere else (the question's points, the
working's, a second point named after the card): that one number takes the card's. The
card names each of its values once (``x_m = 1, y_m = -1``) or is one bracket: a card of
one name's several values (the roots ``x = 2, x = -3``) is no point, and a plain bracket
("crosses the x-axis at (2, 0)", "try the midpoint of (1, 3) and (5, 7)") is no restated
answer (review of #2717).

A value the card rounds differently is the same value (``rounded_end`` holds its spelling).
A name said again with another value is left as written: after the cards it is as often a
check that moves on ("in 6 years D = 12") as a slip. So is every other number.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.modules.chat.card_walk import answer_cards
from app.modules.chat.tex_arithmetic import evaluate, masked, plain_arithmetic
from app.modules.chat.working_numbers import shown_number
from app.services.answer_fence import answer_fence_value

if TYPE_CHECKING:
    from app.modules.chat.finalize_passes import FinalizeState

_NUMBER = r"[-−]?\d+(?:\.\d+)?"
# A point or a list in brackets: "(1, −5)", "$(1, -5)$".
_BRACKET = re.compile(rf"\(\s*{_NUMBER}(?:\s*,\s*{_NUMBER})+\s*\)")
# One set in bold as the closing line's answer: "**(1, −5)**".
_BOLD_BRACKET = re.compile(rf"\*\*\s*(?P<bracket>{_BRACKET.pattern})\s*\*\*")
_IN_BRACKET = re.compile(_NUMBER)
# Where a card's values part: a \quad, a semicolon, a comma outside brackets.
_PARTS = re.compile(r"\\q?quad|;|,(?![^()]*\))")
_UNIT = re.compile(r"\\(?:text|mathrm|textrm|rm)\s*\{[^{}]*\}|\\[,;! ]")


def _value(number: str) -> tuple[float, float] | None:
    plain = plain_arithmetic(number.replace("−", "-"))
    return shown_number(plain) if plain is not None else None


def _same(a: str, b: str) -> bool:
    """Two written numbers are one value: equal, or one the other's rounding."""
    first, second = _value(a), _value(b)
    if first is None or second is None:
        return a == b
    return abs(first[0] - second[0]) <= max(first[1], second[1]) * (1 + 1e-9)


def _card_numbers(body: str) -> list[str]:
    """A card's numbers in order, the values of a bracket among them; none for a card with
    anything but numbers in its values, or one that names one value twice (roots)."""
    value = _UNIT.sub(" ", answer_fence_value(body))
    numbers: list[str] = []
    names: list[str] = []
    for part in _PARTS.split(value):
        name, _equals, side = part.rpartition("=")
        side = side.strip().replace("−", "-")
        if not side:
            continue
        names.append(name.split("=")[0].replace(" ", ""))
        if _BRACKET.fullmatch(side) is not None:
            numbers += _IN_BRACKET.findall(side)
            continue
        plain = plain_arithmetic(side)
        if plain is None or evaluate(plain) is None or shown_number(plain) is None:
            return []
        numbers.append(side)
    one_bracket = len(names) == 1 and len(numbers) > 1
    if not one_bracket and (not all(names) or len(set(names)) != len(names)):
        return []
    return numbers


def hold_closing_values(state: FinalizeState) -> str:
    return held_closing_values(state.text, state.ctx.user_message_content or "")


def held_closing_values(text: str, question: str = "") -> str:
    """``text`` with a bracket in its closing lines put right to the card it restates
    (module docstring). ``question``: the user's message, whose points are givens."""
    cards = list(answer_cards(text))
    if not cards:
        return text
    tail_start = cards[-1].fence.end
    lists = [numbers for card in cards if len(numbers := _card_numbers(card.body(text))) > 1]
    shown = masked(text)
    elsewhere = f"{question}\n{shown[:tail_start]}"
    edits = _bracket_edits(shown[tail_start:], lists, elsewhere)
    for start, end, number in sorted(edits, reverse=True):
        start, end = start + tail_start, end + tail_start
        text = text[:start] + number + text[end:]
    return text


def _written(number: str, like: str) -> str:
    """The card's number with the minus sign the closing line writes."""
    return number.replace("-", "−") if "−" in like or "−" in number else number


def _bracket_edits(tail: str, lists: list[list[str]], elsewhere: str) -> list[tuple[int, int, str]]:
    edits: list[tuple[int, int, str]] = []
    for bold in _BOLD_BRACKET.finditer(tail):
        offset = bold.start("bracket")
        written = list(_IN_BRACKET.finditer(bold["bracket"]))
        numbers = [number.group(0) for number in written]
        if _writes(elsewhere, numbers) or _writes(tail[:offset], numbers):
            continue
        for card in lists:
            if len(card) != len(written):
                continue
            off = [at for at, number in enumerate(numbers) if not _same(number, card[at])]
            if len(off) != 1 or _writes(tail, card):
                continue
            number = written[off[0]]
            span = (offset + number.start(), offset + number.end())
            edits.append((*span, _written(card[off[0]], number[0])))
            break
    return edits


def _writes(text: str, numbers: list[str]) -> bool:
    """``text`` writes a bracket of ``numbers``: a given point, the card's own, one said before."""
    for bracket in _BRACKET.finditer(text):
        written = _IN_BRACKET.findall(bracket.group(0))
        if len(written) == len(numbers) and all(map(_same, written, numbers)):
            return True
    return False
