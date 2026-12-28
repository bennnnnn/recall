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

from app.modules.chat.worked.tex_arithmetic import (
    DISPLAY_MATH,
    evaluate,
    math_statement_spans,
    plain_arithmetic,
    prose_only,
)

_NUMBER = r"(?:\d+(?:\.\d+)?|½)"
_TERM = rf"(?:[(√]\s*)*{_NUMBER}(?:\s*[)²³])*"
_OP = r"(?:[-+−×*÷/·⋅]|\s[x]\s)"
# A sum in a sentence: terms joined by operators, "=" or "≈", one number after it. Never
# the tail of a longer number or a word ("v2 − 3", "1,500 − 20"), nor of a date ("2026-11"),
# nor a piece of TeX's "1{,}700 + 340 = 2{,}040", which a price's "$" before it leaves in the
# sentence: read as 700 + 340 = 2, its right total was written over (2026-12-28).
_SUM = re.compile(
    rf"(?<![\w.,/^\\{{}}-])(?P<left>{_TERM}(?:\s*{_OP}\s*{_TERM})+)\s*(?P<rel>=|≈)\s*"
    rf"(?P<right>[-−]?\d+(?:\.\d+)?)(?![\d²³]|[.,]\d|\{{|[ \u00a0\u202f]\d{{3}}(?!\d)|\s*[-+−×*÷/^(√·⋅]|\s[x]\s)"
)
# What a sum in a sentence may not follow: another operator or number of the same sum
# ("−8 + 16 + 1 = 9" is not "16 + 1 = 9").
_ENDS_A_SUM = re.compile(rf"(?:{_OP}|[\d(√])\s*$")
# What a sum in a sentence is not (review of #2717): a function's argument or a letter's
# coefficient before it ("sin 30 × 2", "x 3 + 4"); a range ("pages 10-20"); a question
# ("True or false: 7 × 8 = 54?"); a sum in a thousands-dot language ("1.500 + 500 = 2.000",
# every decimal three places).
_BEFORE = re.compile(r"(?:\b(?:sin|cos|tan|cot|sec|csc|log|ln|exp|sqrt)|\b[b-zB-HJ-Z])\s*$")
_RANGE = re.compile(r"\d-\d")
_ASKED = re.compile(r"[^\n.!]{0,24}\?")
_THOUSANDS_DOT = re.compile(r"\d\.\d{3}(?!\d)")
_DECIMAL = re.compile(r"\d\.\d+")
# A line longer than this is no sentence of working: its sums are not read.
_LONGEST_LINE = 2000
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


def _sums(reply: str) -> Iterator[tuple[str, int, str, _Shifted]]:
    """Each sum in a sentence: its worked side as written, where that side starts, its
    relation and the match."""
    prose = DISPLAY_MATH.sub(lambda m: " " * len(m.group(0)), prose_only(reply))
    at = 0
    for line in prose.split("\n"):
        if len(line) <= _LONGEST_LINE:
            yield from _line_sums(line, at)
        at += len(line) + 1


def _line_sums(line: str, at: int) -> Iterator[tuple[str, int, str, _Shifted]]:
    for match in _SUM.finditer(line):
        left, start = match["left"], match.start("left")
        # "(1000 ÷ 20 = 50)": the bracket opens the aside, not the sum.
        while left.startswith("(") and left.count("(") > left.count(")"):
            stripped = left[1:].lstrip()
            start, left = start + len(left) - len(stripped), stripped
        if left.count("(") != left.count(")") or _not_a_sum(line, match):
            continue
        yield left, at + start, match["rel"], _Shifted(match, at)


def _not_a_sum(line: str, match: re.Match[str]) -> bool:
    before = line[max(0, match.start() - 8) : match.start()]
    written = match.group(0)
    decimals = _DECIMAL.findall(written)
    return (
        _ENDS_A_SUM.search(before[-3:]) is not None
        or _BEFORE.search(before) is not None
        or _RANGE.search(written) is not None
        or _ASKED.match(line, match.end()) is not None
        or (bool(decimals) and all(_THOUSANDS_DOT.fullmatch(d[-5:]) for d in decimals))
        or _rounded_count(match)
    )


def _rounded_count(match: re.Match[str]) -> bool:
    """A whole number of things a division rounds up or down to ("130 ÷ 40 = 4 buses",
    "47 ÷ 6 = 7 boxes, with 5 left over"): a count the question needs, not its quotient."""
    right = match["right"].replace("−", "-")
    if "." in right or not re.search(r"[÷/]", match["left"]):
        return False
    plain = plain_arithmetic(_as_maths(match["left"]))
    value = evaluate(plain) if plain is not None else None
    return value is not None and not value.is_integer() and abs(value - int(right)) < 1


class _Shifted:
    """A line's match read at its place in the reply."""

    def __init__(self, match: re.Match[str], at: int) -> None:
        self._match, self._at = match, at

    def __getitem__(self, group: str) -> str:
        return self._match[group]

    def start(self, group: str = "") -> int:
        return self._at + (self._match.start(group) if group else self._match.start())

    def end(self, group: str = "") -> int:
        return self._at + (self._match.end(group) if group else self._match.end())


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
