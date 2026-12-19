# ruff: noqa: RUF001 -- a card writes a minus sign as replies do.
"""The answer-card protocol: which ```answer fence the server vouches for.

The phone draws the green check on an ```answer fence only when the fence body
opens with ``verified: true`` (the same header-line style as
``notation: chemistry``). Only the server writes that line, and only on a card
whose value came from a solver: the post-stream fence pass appends it to the
cards it writes, and an instant reply (wholly server text) gets it on every
card. Model text never keeps it:

1. ``strip_forged_verified_markers`` removes the line from the model's reply
   before any server card is added, so the model cannot forge a check.
2. ``normalize_owned_fences`` rewrites every spelling of a model answer fence
   (indented in a list, ``~~~answer``, four backticks, ``` answer``, capital
   ``Answer``, ``result`` / ``final``) to the plain column-0 form, so each
   subject's fence pass sees and demotes all of them, not only ``\\n```answer``.
3. ``modules/chat/verification_claims`` drops the model's own "✅ Verified with SymPy",
   and ``chat.simulation_fences`` its own scenes and structures (``SERVER_DRAWN_LANGS``).

The server writes the line with ``verified_answer_fence`` (post-stream cards) and
``mark_server_answer_fences`` (an instant reply, once, when it is sent). ``land_answer_card``
puts a reply's final answer in one card under one **Answer** heading: the verified card, or
the model's own final line in a card marked ``verified: false`` ("not checked" on the
phone). The fence scan is a linear line scan, no nested regex on untrusted text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from app.services.latex_groups import closed_group_end
from app.services.stem.card_text import (
    approx_as_equals,
    card_maths,
    named_value,
    whole_maths,
    without_emphasis,
    wordy,
)
from app.services.stem.card_value import final_answer_only
from app.services.stem.final_value import is_final_value
from app.services.stem.remark_after_answer import split_tail
from app.services.stem.workout import ANSWER_WORDS
from app.services.text.md_fence_scan import fence_lang as fence_lang
from app.services.text.md_fence_scan import map_closed_fences, read_fence_marker

VERIFIED_ANSWER_MARKER = "verified: true"
UNCHECKED_ANSWER_MARKER = "verified: false"  # a card no solver checked ("not checked")
_CHECK_LINES = frozenset({VERIFIED_ANSWER_MARKER, UNCHECKED_ANSWER_MARKER})
CHEMISTRY_NOTATION_LINE = "notation: chemistry"
# Header lines a client reads off the top of an answer body. Older phone builds
# also wrote ``label: answer`` when they moved an **Answer** heading inside.
ANSWER_HEADER_LINES = _CHECK_LINES | {CHEMISTRY_NOTATION_LINE, "label: answer"}
ANSWER_FENCE_LANGS = ("answer", "result", "final")
# Fences only the server draws (a solver's scene; RDKit's or PubChem's structure), which the
# phone draws as the server's: a model's own never ships (audit SEC-01, 2026-11-13).
SERVER_DRAWN_LANGS = ("simulation", "chem_scene", "molecule", "molecule3d", "mol3d", "3dmol")
# Server-owned fences a model must not ship in any spelling.
OWNED_FENCE_LANGS = (*ANSWER_FENCE_LANGS, *SERVER_DRAWN_LANGS)
# Fences whose body a client may read as an answer card. A marker line inside
# any other fence (```yaml, ```python) is code the user asked for, so it stays.
_MARKER_SCRUB_LANGS = frozenset(
    {*ANSWER_FENCE_LANGS, "", "copy", "text", "plain", "clike", "math", "latex", "tex"}
)


def answer_header_and_value(body: str) -> tuple[list[str], str]:
    """Split the protocol header lines off the top of an answer body."""
    lines = body.replace("\r\n", "\n").strip().split("\n")
    headers: list[str] = []
    while lines and lines[0].strip() in ANSWER_HEADER_LINES:
        headers.append(lines.pop(0).strip())
    return headers, "\n".join(lines).strip()


def answer_fence_value(body: str) -> str:
    """The value a reader sees: the body without its protocol header lines."""
    return answer_header_and_value(body)[1]


def verified_answer_body(body: str) -> str:
    """``body`` marked verified, holding its final answer alone (idempotent)."""
    headers, value = answer_header_and_value(body)
    rest = [line for line in headers if line not in _CHECK_LINES]
    return "\n".join([VERIFIED_ANSWER_MARKER, *rest, final_answer_only(value)]).strip()


def verified_answer_fence(body: str) -> str:
    """The one way the server writes a card it vouches for."""
    return f"```answer\n{verified_answer_body(body)}\n```"


# --- A lenient fence scan for model text -------------------------------------------------


@dataclass(frozen=True)
class _Fence:
    start: int  # line index of the opener
    end: int  # line index of the closer
    lang: str
    tick: str
    prefix: str  # indent and blockquote markers before the opener
    info: str


def _line_prefix(line: str) -> tuple[str, str]:
    """Leading indent and ``>`` quote markers, and the rest of the line."""
    index = 0
    while index < len(line) and line[index] in " \t>":
        index += 1
    return line[:index], line[index:]


def _opener(line: str) -> tuple[str, str, str] | None:
    """(prefix, tick, info) of a fence opener, on the shared lenient grammar.

    ``info`` is as written ("``` answer" keeps its space), so a fence is canonical
    only when it is spelled exactly ```answer.
    """
    marker = read_fence_marker(line, lenient=True)
    if marker is None:
        return None
    tick = marker.char * marker.length
    return marker.prefix, tick, line.rstrip("\r")[len(marker.prefix) + len(tick) :]


def _closes(line: str, tick: str) -> bool:
    marker = read_fence_marker(line, lenient=True)
    return (
        marker is not None
        and not marker.info
        and marker.char == tick[0]
        and (marker.length >= len(tick))
    )


def _scan(lines: list[str]) -> tuple[list[_Fence], dict[int, str]]:
    """Closed fences, and for every line inside an open or closed fence its lang."""
    fences: list[_Fence] = []
    inside: dict[int, str] = {}
    index = 0
    while index < len(lines):
        opened = _opener(lines[index])
        if opened is None:
            index += 1
            continue
        prefix, tick, info = opened
        lang = fence_lang(info)
        cursor = index + 1
        while cursor < len(lines) and not _closes(lines[cursor], tick):
            inside[cursor] = lang
            cursor += 1
        if cursor >= len(lines):
            break  # unclosed: the rest of the reply is this fence's body
        fences.append(_Fence(index, cursor, lang, tick, prefix, info))
        index = cursor + 1
    return fences, inside


def _is_marker_line(line: str) -> bool:
    """``verified: true`` however it is dressed: any case, spacing, or invisible marks."""
    _prefix, rest = _line_prefix(line)
    compact = "".join(
        char
        for char in rest
        if not char.isspace() and unicodedata.category(char) not in {"Cf", "Cc", "Zs"}
    )
    return compact.lower() == "verified:true"


def strip_forged_verified_markers(text: str) -> str:
    """Drop every ``verified: true`` line a model wrote where a client could read it."""
    if "verified" not in text.lower():
        return text
    lines = text.split("\n")
    _fences, inside = _scan(lines)
    kept = [
        line
        for number, line in enumerate(lines)
        if not (_is_marker_line(line) and inside.get(number, "") in _MARKER_SCRUB_LANGS)
    ]
    return "\n".join(kept)


def _dedent(line: str, prefix: str) -> str:
    if line.startswith(prefix):
        return line[len(prefix) :]
    head, rest = _line_prefix(line)
    return rest if len(head) <= len(prefix) else line[len(prefix) :]


def normalize_owned_fences(text: str, langs: tuple[str, ...] = OWNED_FENCE_LANGS) -> str:
    """Rewrite each closed server-owned fence to a column-0 ```lang block.

    The subject fence passes match ``\\n```answer`` exactly. A model that
    indents its answer fence in a list, or writes ``~~~answer`` or four
    backticks, gets the same card on the phone, so it must get the same
    demotion here.
    """
    lower = text.lower()
    if not any(lang in lower for lang in langs):
        return text
    lines = text.split("\n")
    fences, _inside = _scan(lines)
    out: list[str] = []
    cursor = 0
    for fence in fences:
        if fence.lang not in langs:
            continue
        canonical = fence.prefix == "" and fence.tick == "```" and fence.info == fence.lang
        if canonical:
            continue
        out.extend(lines[cursor : fence.start])
        if out and out[-1].strip():
            out.append("")  # a column-0 fence after a list line starts its own block
        out.append(f"```{fence.lang}")
        out.extend(_dedent(line, fence.prefix) for line in lines[fence.start + 1 : fence.end])
        out.append("```")
        if fence.end + 1 < len(lines) and lines[fence.end + 1].strip():
            out.append("")
        cursor = fence.end + 1
    if cursor == 0:
        return text
    out.extend(lines[cursor:])
    return "\n".join(out)


def mark_server_answer_fences(text: str) -> str:
    """Add the verified marker to every answer card in wholly server-written text."""
    ended_open = not text.endswith("\n")
    for lang in ANSWER_FENCE_LANGS:
        # The scan consumes the closer's newline, so the replacement restores it.
        text = map_closed_fences(text, lang, lambda body: verified_answer_fence(body) + "\n")
    return text.rstrip("\n") if ended_open else text


def demote_answer_body(body: str) -> str:
    """A model answer fence as plain prose: its value, never its header lines.

    One line of TeX (``x = 2 \\text{ or } x = 3``) is wrapped in ``$...$`` so
    it reads as math, not as backslashes; chemistry text stays as written.
    """
    headers, value = answer_header_and_value(body)
    if not value:
        return ""
    tex = CHEMISTRY_NOTATION_LINE not in headers and "\n" not in value
    if tex and "$" not in value and any(mark in value for mark in ("\\", "^", "_", "{")):
        value = f"${value}$"
    return f"{value}\n"


def demote_answer_fences(text: str) -> str:
    """Unwrap every answer fence to prose. No solver, so safe after a timeout."""
    text = normalize_owned_fences(text, ANSWER_FENCE_LANGS)
    for lang in ANSWER_FENCE_LANGS:
        text = map_closed_fences(text, lang, demote_answer_body)
    return text


# --- One place for the final answer ------------------------------------------------------

_HEADING_LINE = "**Answer**"
# **Answer**, **Answer:**, **Answer**:, ## Answer, Answer: — the value may follow on the
# line; "Answer the question" has no colon, so it is prose. The word in any app language,
# French's space before its colon too ("**Réponse** :"; STEM live QA, 2026-12-17).
_ANSWER_HEADING = re.compile(
    r"(?P<atx>#{1,4}[ \t]+)?(?P<bold>\*\*)?(?P<word>"
    + "|".join(ANSWER_WORDS)
    + r")(?P<inner>[ \t\u00a0]*:)?(?(bold)\*\*)(?P<outer>[ \t\u00a0]*:)?(?P<rest>.*)",
    re.IGNORECASE,
)
_SPELLED = {word.casefold(): word for word in ANSWER_WORDS}  # "ANSWER" is "**Answer**"
_LIST_MARKER = re.compile(r"(?:[-*+•]|\d{1,3}[.)])[ \t]+")


def _plain_line(line: str, *, hard_break: bool = True) -> str:
    """A line without its quote markers and (``hard_break``) its trailing ``\\`` break.

    Inside a display block a trailing ``\\\\`` is a LaTeX row break and stays."""
    text = line.strip()
    while text.startswith(">"):
        text = text[1:].lstrip()
    return text.rstrip("\\ \t") if hard_break else text


def _value_line(line: str) -> str:
    """A value line as a card shows it: no list marker, no emphasis (``card_text``)."""
    text = _plain_line(line)
    marker = _LIST_MARKER.match(text)
    if marker is not None:
        text = text[marker.end() :]
    text = without_emphasis(text).strip()
    return text.removesuffix(".") if text.endswith("$.") else text


def answer_heading(line: str) -> str | None:
    """The value on an Answer heading's own line ("" for none; bare "Answer" too), else None."""
    match = _ANSWER_HEADING.fullmatch(line.strip())
    if match is None:
        return None
    rest = _value_line(match.group("rest"))
    if match.group("inner") or match.group("outer"):
        return rest
    return "" if not match.group("rest").strip() else None


def _ends_section(line: str) -> bool:
    """A heading line after the answer: ``**Check**``, ``**(b) Speed:** …``, ``## Notes``."""
    text = _plain_line(line)
    if text.startswith("#"):
        return True
    close = text.find("**", 2)
    if not text.startswith("**") or close < 0:
        return False
    label = text[2:close].strip()
    # A bold value (**x = 3**, **35.3 m**) is the answer, not a heading.
    return (
        bool(label)
        and (label[0].isalpha() or label[0] == "(")
        and not any(mark in label for mark in "=\u2248$\\^_{}")
    )


_EQUATION_START = re.compile(r"[^\s=]+\s*=")
_LATEX_COMMAND = re.compile(r"\\[A-Za-z]+")
_WORD = re.compile(r"[A-Za-z]{3,}")


# Display maths spanning lines: its opener and the closer that ends it.
_DISPLAY = {"$$": "$$", "\\[": "\\]"}


def _is_maths(line: str) -> bool:
    """``$…$``, ``\\[…``, or a bare equation: one name before the ``=`` or ``≈``
    (``Area = 12 cm²``) or no words at all (``2x + 3 - 3 = 7 - 3``). "So x = 3 is the
    answer." is a sentence."""
    text = approx_as_equals(_value_line(line))
    return (
        text.startswith(("$", "\\[", "\\("))
        or _EQUATION_START.match(text) is not None
        or ("=" in text and _WORD.search(_LATEX_COMMAND.sub("", text)) is None)
    )


def _answer_values(
    lines: list[str], start: int, *, labelled: bool = False
) -> tuple[list[tuple[int, str]], int, bool]:
    """``(first line, value)`` for each value from ``start``, the last line read, and
    whether an answer card already follows the heading.

    After the first value only lines of maths (``_continues``) are values, to a fence, a
    heading or a sentence, and past a blank line only into another line of maths, so a
    sentence after the answer stays after it. A ``$$`` or ``\\[`` block is one value."""
    values: list[tuple[int, str]] = []
    index, end = start, start - 1
    while index < len(lines):
        if not lines[index].strip():
            follow = index + 1
            while follow < len(lines) and not lines[follow].strip():
                follow += 1
            if follow == len(lines) or (
                values and _opener(lines[follow]) is None and not _is_maths(lines[follow])
            ):
                break
            index = follow
        opened = _opener(lines[index])
        if opened is not None:
            card = fence_lang(opened[2]) in ANSWER_FENCE_LANGS
            return values, end, card and _card_holds(lines, index, values)
        line = lines[index]
        if _ends_section(line) or (values and not _continues(line, values, labelled)):
            break
        if values and _restates_values(lines[index], values):
            # "**x = 3** and **y = 1**" under "$x = 3$" and "$y = 1$" says the values again:
            # it stays a line under the card, never a third value on it ("$y = 1$, x = 3 and
            # y = 1", 2026-12-14).
            break
        first, text = index, _value_line(lines[index])
        raw = _plain_line(lines[index], hard_break=False)
        opener = next((mark for mark in _DISPLAY if raw.startswith(mark)), None)
        if opener is not None and (raw == opener or not raw.endswith(_DISPLAY[opener])):
            block = [raw]
            while index + 1 < len(lines) and lines[index + 1].strip():
                index += 1
                block.append(_plain_line(lines[index], hard_break=False))
                if block[-1].endswith(_DISPLAY[opener]):
                    break
            text = "\n".join(block)
        values.append((first, text))
        end = index
        index += 1
    return values, end, False


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _card_holds(lines: list[str], opener: int, values: list[tuple[int, str]]) -> bool:
    """Whether the answer card opening at ``opener`` holds the values above it: none above,
    or one of their numbers in it. A card of something else (a remark set as a sentence card,
    "i = 1 because sugar is no electrolyte") leaves 0.93 °C above it to be carded, never a
    loose line (chemistry round, 2026-12-18)."""
    if not values:
        return True
    body: list[str] = []
    for line in lines[opener + 1 :]:
        if line.lstrip().startswith("```"):
            break
        body.append(line)
    above = {float(n) for _, value in values for n in _NUMBER.findall(value)}
    held = {float(n) for n in _NUMBER.findall("\n".join(body))}
    return not above or bool(above & held)


# A value named by a short label: "Time in the air: $5.08\,\mathrm{s}$".
_LABELLED = re.compile(r"[A-Za-z][\w ()'-]{0,40}:[ \t]*\$([^$\n]+)\$")


def _continues(line: str, values: list[tuple[int, str]], labelled: bool) -> bool:
    """The Answer's next value: maths, or (``labelled``: a card of the reply's own values) a
    labelled final value under one ("Time in the air: $5.08 s$" over "Horizontal distance:
    $207.22 m$"), never a check's sum or a checked card's: it would put out momentum's line."""
    if _is_maths(line):
        return True
    pair = [_LABELLED.fullmatch(text) for text in (_value_line(line), values[-1][1])]
    final = all(match and is_final_value(approx_as_equals(match.group(1))) for match in pair)
    return labelled and final


# "x = 3", "$y_1 = -1.5$", "**P = 14**": a name and the number it is.
_NAMED_NUMBER = re.compile(r"([A-Za-z][A-Za-z0-9_{}]*)\s*=\s*(-?\d+(?:\.\d+)?)(?![\d.])")


def _named_numbers(text: str) -> set[tuple[str, str]]:
    plain = re.sub(r"[$*\\]|\s+", " ", text)
    return {(name, number) for name, number in _NAMED_NUMBER.findall(plain)}


def _restates_values(line: str, values: list[tuple[int, str]]) -> bool:
    """A line that names two or more values and says them again: each one above it already
    ("**x = 3** and **y = 1**" under "$x = 3$" and "$y = 1$"), or, written in words, one
    above it and others no value above names ("x = 3 and y = 1" under part (b)'s "$y = 1$").
    A line that adds a value of a name above ("$x = 2$ or $x = -2$" under "$x = 2$") or is all
    maths ("$x = 3, y = 1$") is the answer itself."""
    said = _named_numbers(line)
    above = set().union(*(_named_numbers(value) for _, value in values))
    if len(said) < 2 or not said & above:
        return False
    if said <= above:
        return True
    named_above = {name for name, _ in above}
    added = {name for name, _ in said - above}
    return not added & named_above and "$" not in line and "\\(" not in line


def _card_start(values: list[tuple[int, str]]) -> int:
    """Where the card's values begin: the last one, and the final values just before it
    (both roots, ``x = 2`` and ``x = -2``); earlier lines are working."""
    start = len(values) - 1
    while start > 0 and all(
        is_final_value(approx_as_equals(values[i][1])) for i in (start - 1, start)
    ):
        start -= 1
    return start


def _last_answer_heading(lines: list[str], inside: dict[int, str]) -> tuple[int, str]:
    """The line of the reply's last Answer heading outside fences (-1 for none), and the
    value written on that line."""
    heading, same_line = -1, ""
    for number, line in enumerate(lines):
        found = None if number in inside else answer_heading(line)
        if found is not None:
            heading, same_line = number, found
    return heading, same_line


def stated_answers(text: str) -> tuple[str | None, str | None]:
    """What a reply states as its answer: the last line its last Answer section holds, and
    the last line of maths in its working (above that section, or at its end); None for
    either it lacks, and for both when the reply already carries a card. A closing
    ``\\boxed{…}`` is read as the Answer it becomes (``land_answer_card``)."""
    lines = _boxed_as_answer(text).split("\n")
    _fences, inside = _scan(lines)
    heading, same_line = _last_answer_heading(lines, inside)
    answer: str | None = None
    if heading >= 0:
        if same_line:
            lines[heading] = same_line
        values, _end, landed = _answer_values(lines, heading if same_line else heading + 1)
        if landed:
            return None, None
        answer = values[-1][1] if values else None
    working: str | None = None
    above = lines[:heading] if heading >= 0 else lines
    for number in range(len(above) - 1, -1, -1):
        if number not in inside and above[number].strip():
            line = above[number]
            if _opener(line) is None and not _closes(line, "```") and _is_maths(line):
                working = _value_line(line)
            break
    return answer, working


_BOXED = re.compile(r"\\boxed\s*\{")
# What may frame a box: maths delimiters, spacing and closing punctuation.
_BOX_FRAME = re.compile(r"\$+|\\[\[\]()]|\\[,;:! ]|\\q?quad\b|[\s.,;:]")


def _boxed_block(text: str) -> tuple[int, int, str] | None:
    """``(first line, last line, value)`` of a reply's closing ``\\boxed{…}``: the last
    paragraph outside fences (a picture may follow it) when it is one box and nothing else,
    and the reply has no Answer heading. None otherwise."""
    lines = text.split("\n")
    fences, inside = _scan(lines)
    if _last_answer_heading(lines, inside)[0] >= 0:
        return None
    fenced = set(inside) | {fence.start for fence in fences} | {fence.end for fence in fences}
    last = next(
        (n for n in range(len(lines) - 1, -1, -1) if n not in fenced and lines[n].strip()), None
    )
    if last is None:
        return None
    first = last
    while first > 0 and first - 1 not in fenced and lines[first - 1].strip():
        first -= 1
    block = " ".join(line.strip() for line in lines[first : last + 1])
    boxes = list(_BOXED.finditer(block))
    if len(boxes) != 1:
        return None  # two roots boxed apart ("\\boxed{x = 2} or \\boxed{x = -3}") are no one value
    opened = boxes[0]
    end = closed_group_end(block, opened.end() - 1)
    if end is None:
        return None
    # The box alone in its display: words beside it ("square units, not the signed 3/2",
    # "is one root and x = -3 the other") would be lost from the card.
    if _BOX_FRAME.sub("", block[: opened.start()] + block[end:]):
        return None
    return first, last, " ".join(block[opened.end() : end - 1].split())


def boxes_its_answer(text: str) -> bool:
    """The reply closes on a boxed value and has no Answer heading (``land_answer_card``
    cards it)."""
    return _boxed_block(text) is not None


def _boxed_as_answer(text: str) -> str:
    """A closing ``\\boxed{…}`` is the reply's answer, written as an Answer section: a
    model that boxed its result in ``\\[…\\]`` or ``$$…$$`` showed it in a box of its own,
    unlike every other reply's card (live round, 2026-11-16)."""
    boxed = _boxed_block(text)
    if boxed is None:
        return text
    first, last, value = boxed
    lines = text.split("\n")
    return "\n".join([*lines[:first], _HEADING_LINE, f"${value}$", *lines[last + 1 :]])


# A value in bold in a sentence: a number and its unit, "**2.03 mm**", "**4.62%**",
# "**0.24 W**". A direction or a word in bold is no value.
_BOLD_QUANTITY = re.compile(
    r"\*\*\s*(?P<number>[-−]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
    r"(?:\s*(?P<unit>[^*\s](?:[^*\n]*[^*\s])?))?\s*\*\*"
)
_BOLD = re.compile(r"\*\*[^*\n]+\*\*")
# The Answer heading a line opens with, its value after it: "**Answer:** The rate is ...".
_HEADING_ON_LINE = re.compile(r"^\s*(?:#{1,4}\s+)?\*\*[^*\n]*\*\*:?")


def bold_quantity(sentence: str) -> str | None:
    """The one value a sentence sets in bold, as a card's maths ("2.03\\,\\mathrm{mm}"); None
    when it bolds no value, or more than a value and its unit (a speed and a direction)."""
    bolds = _BOLD.findall(sentence)
    found = _BOLD_QUANTITY.fullmatch(bolds[0]) if len(bolds) == 1 else None
    if found is None:
        return None
    number, unit = found["number"].replace("−", "-"), found["unit"]
    if not unit:
        return number
    if unit == "%":
        return f"{number}\\%"
    # A value and its unit, nothing more: "**5 m/s north**" is no unit (review of #2604).
    from app.services.law_binding.units import dimension_of

    if dimension_of(unit.replace("·", "*").replace("⋅", "*")) is None:
        return None
    return f"{number}\\,\\mathrm{{{unit}}}"


def land_answer_card(
    text: str,
    verified_body: str | None,
    *,
    above: str | None = None,
    verified: bool = True,
    school: bool = False,
) -> str:
    """Put the reply's final answer in one card under one Answer heading, in its own word.

    The reply's last Answer section (``**Answer**``, ``**Answer:** $x = 3$``, ``## Answer``)
    outside code fences gets a card: the server's verified card when ``verified_body`` is
    given, else the section's last line of maths (with the plain values just before it, so
    both roots stay) marked ``verified: false``. Earlier lines under the heading are working,
    kept above it; a sentence after the answer stays below. ``above`` (a correction line) goes
    right above the heading. With no Answer section, a verified card is added at the end
    unless the reply has one; an unverified reply, or one not in maths, is left as written.
    ``verified=False``: the server's value from a reading no solver checked, marked
    ``verified: false`` (``chat.formal_turn``)."""
    text = _boxed_as_answer(text)
    lines = text.split("\n")
    written_lines = list(lines)
    fences, inside = _scan(lines)
    heading, same_line = _last_answer_heading(lines, inside)
    # The heading's own word ("**Respuesta:** $x = 3$"), read before its value takes the line.
    word = _ANSWER_HEADING.fullmatch(lines[heading].strip()) if heading >= 0 else None
    if same_line:
        written_lines[heading] = _HEADING_ON_LINE.sub("", written_lines[heading], count=1)
    said = ""
    values: list[tuple[int, str]] = []
    if heading < 0:
        if verified_body is None or any(fence.lang in ANSWER_FENCE_LANGS for fence in fences):
            return text
        heading = end = len(lines)
    else:
        if same_line:
            # The value on the heading's own line is the section's first line.
            lines[heading] = same_line
        values, end, landed = _answer_values(
            lines, heading if same_line else heading + 1, labelled=verified_body is None
        )
        if landed:
            return text
        end = max(end, heading)
    shown = _card_start(values) if values else 0
    if verified_body is not None and not verified:
        value = card_maths(answer_fence_value(verified_body))
        card = f"```answer\n{UNCHECKED_ANSWER_MARKER}\n{value}\n```"
    elif verified_body is not None:
        card = verified_answer_fence(verified_body)
    else:
        parts = [v for _, v in values[shown:]] or [""]
        maths = False
        if len(parts) == 1:
            value, said = split_tail(named_value(answer_header_and_value(parts[0])[1]))
        else:
            # Both roots, or each value a part asks for, on one line: a card draws one line
            # of maths, each value with its own note ("$f_{max} = 15$ (at x = 3)"). Values
            # that are all maths are one formula, set apart by a space: "$r = 7$, $R = 32.5$"
            # was drawn as a sentence of maths pieces (hard geometry round, 2026-11-21).
            wholes = [whole_maths(part) for part in parts]
            # Values each all maths are maths, named or not: a column and its size ("(4; -3)
            # m/s" over "5 m/s") lost their card for want of an "=" (vector corpus, 2026-11-25).
            maths = all(wholes)
            if maths:
                value = ",\\quad ".join(" ".join(str(tex).split()) for tex in wholes)
            else:
                value = ", ".join(" ".join(part.split()) for part in parts)
        if value.startswith("\\[") and value.endswith("\\]"):
            value = f"$${value[2:-2]}$$"  # the card reads $$ display maths
        # A card draws maths; "Paris" under a quiz's Answer, a paragraph or a sentence stays,
        # but a sentence that bolds its one value ("The height is approximately **2.03
        # mm**.") answers with that value: it is the card, and the sentence stays under it.
        if not maths and (
            ("$" not in value and "=" not in approx_as_equals(value)) or wordy(value)
        ):
            written = written_lines[values[shown][0]] if len(parts) == 1 and values else ""
            # Only on a school question: a quiz's "about **6 years**" or a recipe's "**2 cups**"
            # is no worked card, under any heading (review of #2604).
            bolded = bold_quantity(written) if school and "$" not in written else None
            if bolded is None:
                return text
            value, said = bolded, " ".join(written.split())
        card = f"```answer\n{UNCHECKED_ANSWER_MARKER}\n{card_maths(value)}\n```"
    steps = lines[values[0][0] : values[shown][0]] if values else []
    while steps and not steps[-1].strip():
        steps.pop()
    before = lines[:heading]
    while before and (not before[-1].strip() or answer_heading(before[-1]) == ""):
        before.pop()
    block = [*steps, *([""] if steps else []), *([above, ""] if above else [])]
    title = _HEADING_LINE if word is None else f"**{_SPELLED[word.group('word').casefold()]}**"
    block += [title, "", card, *(["", said] if said else [])]  # what's said, under it
    after = lines[end + 1 :]
    if after and after[0].strip():
        after = ["", *after]
    return "\n".join([*before, *([""] if before else []), *block, *after])


def map_outside_fences(text: str, transform: Callable[[str], str]) -> str:
    """Apply ``transform`` to each run of lines outside any fence."""
    lines = text.split("\n")
    fences, inside = _scan(lines)
    fenced = set(inside)
    for fence in fences:
        fenced.update((fence.start, fence.end))
    if not fenced:
        return transform(text)
    # An unclosed fence's opener line is fenced too.
    for number in inside:
        opener = number - 1
        while opener >= 0 and opener in inside:
            opener -= 1
        if opener >= 0:
            fenced.add(opener)
    out: list[str] = []
    run: list[str] = []
    for number, line in enumerate(lines):
        if number in fenced:
            if run:
                out.append(transform("\n".join(run)))
                run = []
            out.append(line)
        else:
            run.append(line)
    if run:
        out.append(transform("\n".join(run)))
    return "\n".join(out)
