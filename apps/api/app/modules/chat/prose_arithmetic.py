# ruff: noqa: RUF001, RUF002, RUF003 -- the module reads the minus, times and divide signs as a reply writes them.
"""Arithmetic a reply writes in its sentences, read as the working check reads its maths.

The working check held every ``$…$`` line to its value, and nothing outside one. A reply
that explains its answer in words does its sums there: "the net force down the slope is
24.5 − 8.5 = 16.0 N, and 16.0 ÷ 5 = 3.21 m/s²", "1000 ÷ 20 = 50" (walkthrough and physics
round, 2026-12-02). A sum written in a sentence is a step like any other: numbers joined by
operators, said to equal one number, with its unit after it or none.

``prose_statement_spans`` gives each such sum in the working check's form: the worked side
as the maths the checker reads (``÷`` and ``×`` as signs, ``5.66²`` as a power, ``√98`` as a
root, ``½`` as a half), then the relation, then the number exactly where the reply writes it,
so a fix to it lands on the reply's own digits. A side with a word or a unit in it, a
number with a thousands comma, and anything in code, a fence or maths already read is not
one. ``statement_spans`` is both kinds in reading order.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from app.modules.chat.tex_arithmetic import DISPLAY_MATH, math_statement_spans, prose_only

_NUMBER = r"(?:\d+(?:\.\d+)?|½)"
_TERM = rf"(?:[(√]\s*)*{_NUMBER}(?:\s*[)²³])*"
_OP = r"(?:[-+−×*÷/·⋅]|\s[x]\s)"
# A sum in a sentence: terms joined by operators, "=" or "≈", one number after it. Never
# the tail of a longer number or a word ("v2 − 3", "1,500 − 20"), nor of a date ("2026-11").
_SUM = re.compile(
    rf"(?<![\w.,/^\\-])(?P<left>{_TERM}(?:\s*{_OP}\s*{_TERM})+)\s*(?P<rel>=|≈)\s*"
    rf"(?P<right>[-−]?\d+(?:\.\d+)?)(?![\d²³]|[.,]\d|[ \u00a0\u202f]\d{{3}}(?!\d)|\s*[-+−×*÷/^(√])"
)
# What a sum in a sentence may not follow: another operator or number of the same sum
# ("−8 + 16 + 1 = 9" is not "16 + 1 = 9").
_ENDS_A_SUM = re.compile(rf"(?:{_OP}|[\d(√])\s*$")
# A run of raised digits is one power: 2³² is 2^{32}, never (2³)².
_POWERS = re.compile(r"[²³]+")
_RAISED = str.maketrans({"²": "2", "³": "3"})
_ROOT = re.compile(r"√\s*(\d+(?:\.\d+)?|\([^()]*\))")


def _as_maths(side: str) -> str:
    """A sentence's worked side as the maths ``plain_arithmetic`` reads."""
    side = re.sub(r"\s[x]\s", r" \\times ", side)
    side = side.replace("½", r"\frac{1}{2}")
    side = _ROOT.sub(lambda m: r"\sqrt{" + m.group(1).strip("()") + "}", side)
    return _POWERS.sub(lambda m: "^{" + m.group(0).translate(_RAISED) + "}", side)


def _sums(reply: str) -> Iterator[tuple[str, int, str, re.Match[str]]]:
    """Each sum in a sentence: its worked side as written, where that side starts, its
    relation and the match."""
    prose = DISPLAY_MATH.sub(lambda m: " " * len(m.group(0)), prose_only(reply))
    for match in _SUM.finditer(prose):
        left, start = match["left"], match.start("left")
        # "(1000 ÷ 20 = 50)": the bracket opens the aside, not the sum.
        while left.startswith("(") and left.count("(") > left.count(")"):
            stripped = left[1:].lstrip()
            start, left = start + len(left) - len(stripped), stripped
        if left.count("(") != left.count(")"):
            continue
        if _ENDS_A_SUM.search(prose[max(0, match.start() - 3) : match.start()]):
            continue
        yield left, start, match["rel"], match


def prose_statement_spans(reply: str, *, exact: bool = False) -> Iterator[tuple[str, bool, int]]:
    """Each sum the reply writes in a sentence, as (statement, follows, start): the worked
    side in maths, its relation, and the number where the reply writes it (the start puts
    the number at its own place). Never one that follows the line before it. ``exact``:
    only the sums whose worked side is read as written (no ², √ or ½ to rewrite), each
    statement the reply's own text, so every part of it is at its place."""
    for left, start, relation, match in _sums(reply):
        maths = _as_maths(left)
        if maths == left:
            yield reply[start : match.end("right")], False, start
        elif not exact:
            head = f"{maths} {relation} "
            yield head + match["right"], False, match.start("right") - len(head)


def prose_sum_spans(reply: str) -> list[tuple[int, int]]:
    """Where each sum in a sentence is: a wrong number left there is still read."""
    return [(start, match.end("right")) for _left, start, _rel, match in _sums(reply)]


def statement_spans(reply: str, *, exact: bool = False) -> list[tuple[str, bool, int]]:
    """Every statement of the reply's maths (``math_statement_spans``) and of its sentences
    (``prose_statement_spans``), in reading order."""
    spans = [*math_statement_spans(reply), *prose_statement_spans(reply, exact=exact)]
    return sorted(spans, key=lambda span: span[2])
