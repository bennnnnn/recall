"""A run of working under a heading that opens on a bare "=", given the left side it continues.

A reply's working may open a section on "=": "**Substitution**", then "$= (3^2 + 3) - (1^2 +
1)$", continuing the equation under the heading before it, "$\\int_{1}^{3} (2x + 1)\\,dx =
\\left[x^2 + x\\right]_{1}^{3}$". Under its own heading the run is equal to nothing (owner,
2026-12-14: "the f(x) was supposed to be before ="). Its first line takes that equation's
left side, "$\\int_{1}^{3} (2x + 1)\\,dx = (3^2 + 3) - (1^2 + 1)$", when the run's first value
is the value the equation's right side ends on: both worked out as numbers, an evaluation
bracket [F(x)]ₐᵇ as F(b) - F(a). Anything else is left as written: a right side with a letter
left in it ("F(x) = x^2 + x", then "= 12 - 2", the antiderivative's values at the limits, not
F(x)), a value that differs, an equation with no left side of its own or with a "≈" or an
inequality in it, anything but headings and blank lines between the two, or a heading a run
never continues across (an answer, the question's sections, a part's label). Server text
always opens its runs with their left side. Pure: no IO, nothing eval-ed
(``tex_arithmetic.evaluate``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.chat.worked.statement_sides import top_relations
from app.modules.chat.worked.tex_arithmetic import evaluate, plain_arithmetic
from app.services.text.md_fence_scan import iter_fences

# A heading alone on its line: bold, a numbered move's bold line with the rule after its dash
# ("**2. Evaluate at the bounds** — Substitution", ``MATH_WORKOUT_PROMPT_RULE``), or a markdown
# heading.
_HEADING = re.compile(r"^(?:\*\*[^*\n]+\*\*:?(?: [\u2014\u2013-] [^\n]*)?|#{1,6} \S[^\n]*)$")
# Headings a run never continues across: the answer, the question's sections, a part.
_STOPS = re.compile(
    r"^(?:#{1,6} )?\**\s*(?:answer|given|required|find|question|part\b|\(?[a-z]\)|\(?[ivx]+\))",
    re.IGNORECASE,
)
# A line of maths: its opener and closer, the longest first.
_DELIMITERS = (("$$", "$$"), ("\\[", "\\]"), ("\\(", "\\)"), ("$", "$"))
# A relation a left side cannot be carried across: a rounding or an inequality.
_NOT_EQUAL = re.compile(r"[<>≤≥≠≈]|\\(?:approx|le|ge|leq|geq|lt|gt|ne|neq|sim)(?![A-Za-z])")
# An evaluation bracket's opener and closer: [F(x)]_a^b.
_BRACKETS = (
    ("\\left[", "\\right]"),
    ("\\left.", "\\right|"),
    ("\\Bigg[", "\\Bigg]"),
    ("\\bigg[", "\\bigg]"),
    ("\\Big[", "\\Big]"),
    ("\\big[", "\\big]"),
    ("[", "]"),
)
_COMMAND = re.compile(r"\\[A-Za-z]+")
_LETTER = re.compile(r"[A-Za-z]")
_NUMBER = re.compile(r"-?\d+(?:\.(\d+))?")
_EXACT = 1e-9
# A function written before a bare number or pi, "\\cos \\pi": its argument in brackets, as
# the arithmetic reader takes it ("\\cos(\\pi)").
_BARE_ARGUMENT = re.compile(
    r"(\\(?:sin|cos|tan|ln|log|exp))\s*(\\pi(?![A-Za-z])|\d+(?:\.\d+)?)(?![\d.^])"
)


@dataclass(frozen=True)
class _Maths:
    """A line of maths: what comes before its tex (indent and opener), the tex, and the
    closer with what follows it (a note after an em dash, a line break's two spaces)."""

    head: str
    tex: str
    tail: str


def give_runs_their_left_side(text: str) -> str:
    """``text`` with every run of working that opens a section on a bare "=" given the left
    side of the equation it continues, where its value says it does."""
    if "=" not in text:
        return text
    lines = text.split("\n")
    fenced = _fenced_lines(text)
    changed = False
    for index, line in enumerate(lines):
        bare = None if index in fenced else _maths(line)
        if bare is None or not _opens_bare(bare.tex):
            continue
        side = _left_side(lines, index, fenced, bare.tex)
        if side is None:
            continue
        lines[index] = f"{bare.head}{side} {bare.tex.lstrip()}{bare.tail}"
        changed = True
    return "\n".join(lines) if changed else text


def _fenced_lines(text: str) -> set[int]:
    """The lines inside a code fence, its marker lines included."""
    inside: set[int] = set()
    for fence in iter_fences(text):
        first = text.count("\n", 0, fence.start)
        last = text.count("\n", 0, max(fence.start, fence.end - 1))
        inside.update(range(first, last + 1))
    return inside


def _maths(line: str) -> _Maths | None:
    """The line as one span of maths, a note after it allowed; None for any other line."""
    stripped = line.lstrip()
    indent = line[: len(line) - len(stripped)]
    for opener, closer in _DELIMITERS:
        if not stripped.startswith(opener):
            continue
        end = stripped.find(closer, len(opener))
        if end < 0:
            return None
        tex, tail = stripped[len(opener) : end], stripped[end:]
        after = tail[len(closer) :].strip()
        if not tex.strip() or "$" in tex or (after and not after.startswith("—")):
            return None
        return _Maths(indent + opener, tex, tail)
    return None


def _opens_bare(tex: str) -> bool:
    opened = tex.lstrip()
    return opened.startswith("=") and not opened.startswith("==")


def _left_side(lines: list[str], index: int, fenced: set[int], bare: str) -> str | None:
    """The left side the run opening on line ``index`` continues, or None."""
    above = _skip_blank(lines, index - 1)
    if above < 0 or not _is_heading(lines[above]):
        return None  # a run under no heading of its own: a continued line
    while above >= 0 and (not lines[above].strip() or _is_heading(lines[above])):
        if lines[above].strip() and _STOPS.match(lines[above].strip()):
            return None
        above -= 1
    if above < 0 or above in fenced:
        return None
    ending = _maths(lines[above])
    if ending is None:
        return None
    opener = _run_opener(lines, above, fenced)
    if opener is None:
        return None
    left = opener[: top_relations(opener)[0].start()].strip()
    right = _last_side(ending.tex)
    first = _first_side(bare.lstrip()[1:])
    if not left or right is None or first is None or not _same_value(right, first):
        return None
    return left


def _skip_blank(lines: list[str], at: int) -> int:
    while at >= 0 and not lines[at].strip():
        at -= 1
    return at


def _is_heading(line: str) -> bool:
    return _HEADING.match(line.strip()) is not None


def _run_opener(lines: list[str], at: int, fenced: set[int]) -> str | None:
    """The tex of the line that opens the run ending on line ``at``: that line, or, when
    it opens on "=" too, the nearest line above it with a left side, over maths and blank
    lines only. None when a line of the run relates by anything but "=" or none opens it."""
    while at >= 0:
        line = None if at in fenced else _maths(lines[at])
        if line is None or _NOT_EQUAL.search(line.tex) or not top_relations(line.tex):
            return None
        if not _opens_bare(line.tex):
            return line.tex
        at = _skip_blank(lines, at - 1)
    return None


def _last_side(tex: str) -> str | None:
    relations = top_relations(tex)
    return tex[relations[-1].end() :].strip() if relations else None


def _first_side(tex: str) -> str | None:
    relations = top_relations(tex)
    side = tex[: relations[0].start()] if relations else tex
    return side.strip() or None


def _same_value(right: str, first: str) -> bool:
    """``first`` is the value ``right`` stands for: equal, or ``first`` that value rounded
    to its own places."""
    worked, plain = _value(right), plain_arithmetic(_bracketed(first))
    stated = evaluate(plain) if plain is not None else None
    if worked is None or stated is None:
        return False
    number = _NUMBER.fullmatch(plain or "")
    places = len(number.group(1)) if number is not None and number.group(1) else None
    reach = _EXACT * max(1.0, abs(worked)) if places is None else 0.5 / 10.0**places + _EXACT
    return abs(worked - stated) <= reach


def _value(tex: str) -> float | None:
    """``tex`` worked out: numbers, or an evaluation bracket F(b) - F(a)."""
    plain = plain_arithmetic(_bracketed(tex))
    if plain is not None:
        return evaluate(plain)
    bracket = _evaluation_bracket(tex)
    if bracket is None:
        return None
    inside, low, high = bracket
    letters = set(_LETTER.findall(_COMMAND.sub(" ", inside)))
    if len(letters) != 1:
        return None
    (letter,) = letters
    values = [_number(_put(inside, letter, limit)) for limit in (high, low)]
    if values[0] is None or values[1] is None:
        return None
    return values[0] - values[1]


def _bracketed(tex: str) -> str:
    return _BARE_ARGUMENT.sub(r"\1(\2)", tex)


def _number(tex: str) -> float | None:
    plain = plain_arithmetic(_bracketed(tex))
    return evaluate(plain) if plain is not None else None


def _put(tex: str, letter: str, value: str) -> str:
    """``tex`` with ``value`` in brackets for each ``letter`` outside a command's name."""
    out: list[str] = []
    at = 0
    while at < len(tex):
        if tex[at] == "\\":
            end = at + 1
            while end < len(tex) and tex[end].isalpha():
                end += 1
            end = max(end, min(at + 2, len(tex)))  # "\," and its like: two characters
            out.append(tex[at:end])
            at = end
            continue
        out.append(f"({value})" if tex[at] == letter else tex[at])
        at += 1
    return "".join(out)


def _evaluation_bracket(tex: str) -> tuple[str, str, str] | None:
    """``tex`` as [F]ₐᵇ: (F, a, b); None for anything else."""
    text = tex.strip()
    for opener, closer in _BRACKETS:
        if not text.startswith(opener):
            continue
        end = text.rfind(closer)
        if end <= len(opener):
            return None
        limits = _limits(text[end + len(closer) :])
        inside = text[len(opener) : end]
        if limits is None or not _balanced(inside):
            return None
        return inside, *limits
    return None


def _limits(scripts: str) -> tuple[str, str] | None:
    """A bracket's limits, ``_{a}^{b}`` or ``^{b}_{a}``: (a, b)."""
    found: dict[str, str] = {}
    at = 0
    while at < len(scripts):
        if scripts[at].isspace():
            at += 1
            continue
        mark = scripts[at]
        if mark not in "_^" or mark in found:
            return None
        token = _script(scripts, at + 1)
        if token is None:
            return None
        found[mark], at = token
    return (found["_"], found["^"]) if len(found) == 2 else None


def _script(text: str, at: int) -> tuple[str, int] | None:
    """The script after a ``_`` or ``^``: a braced group's content, or one character."""
    while at < len(text) and text[at].isspace():
        at += 1
    if at >= len(text):
        return None
    if text[at] != "{":
        return (text[at], at + 1) if text[at].isalnum() else None
    depth = 0
    for end in range(at, len(text)):
        depth += (text[end] == "{") - (text[end] == "}")
        if depth == 0:
            return text[at + 1 : end].strip(), end + 1
    return None


def _balanced(tex: str) -> bool:
    depth = 0
    for char in tex:
        depth += (char in "({[") - (char in ")}]")
        if depth < 0:
            return False
    return depth == 0
