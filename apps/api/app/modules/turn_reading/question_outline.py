"""A message's labelled questions, as a tree: "1. … (a) … (b) … 2. …".

A worksheet labels its questions in any style (1 2 3, a b c, i ii iii, Q1), nests one style
under another, skips a number, repeats one, or mistypes one ("1, w, 3"). ``question_outline``
reads the labels alone: which run each belongs to and what stands under it. Whether the
questions are separate or one question's parts is the planner's to say
(``chat.turn_prep.worksheet``).

A label continues the innermost run it is the next of; else the first of a style not yet open
starts a run under the question before it. At a line's start a run may also skip or repeat a
label, and a label of no run between its neighbours ("1, w, 3") is the missing one mistyped.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Literal

# The most questions one message is planned as.
MAX_QUESTIONS = 20

_Style = Literal["number", "letter", "roman"]
_NAME = r"[0-9]{1,2}|[ivxIVX]{1,5}|[A-Za-z]"
# "1.", "(a)", "ii)", "**3.**", "Q4", "Question 5:" where a line starts, and "1a." / "1(a)",
# a question's label and its first part's in one.
_AT_LINE = re.compile(
    # Never "> 1. …": a quoted list is somebody else's words.
    r"^[ \t*#]*(?:"
    rf"(?:question|problem|exercise)[ \t]?(?P<asked>[0-9]{{1,2}})"
    r"(?:[.):]|(?=\**(?:[ \t]+(?-i:[A-Z])|[ \t]*$)))"
    # "Q3 Earnings for Apple?" is a quarter: a bare Q needs its mark or a question's word.
    r"|q[ \t]?(?P<short>[0-9]{1,2})"
    r"(?:[.):]|(?=\**(?:[ \t]+(?:what|who|whom|whose|when|where|which|why|how|is|are|do|does|did|"
    r"can|find|solve|calculate|explain|define|name|list|describe|state)\b|[ \t]*$)))"
    r"|(?P<outer>[0-9]{1,2})[ \t]?\(?(?P<inner>[a-h])[.)]"
    rf"|\(?(?P<name>{_NAME})[.)](?![0-9])"
    r")\**(?=[\s($\\]|$)",
    re.IGNORECASE | re.MULTILINE,
)
# Inside a line: "(a)" after a space, "a)" or "2." where a sentence starts.
_IN_LINE = re.compile(
    rf"(?:(?<=[ \t])\((?P<bracketed>{_NAME})\)|(?<=[.?!:;])[ \t]+(?:(?P<name>{_NAME})[.)]"
    r"|(?i:q|question[ \t])(?P<asked>[0-9]{1,2})[.):]))(?=[ \t])"
)
# "1b)" under "1a)": the question's number again before its next part.
_REPEATED_NUMBER = re.compile(r"(?mi)^[ \t]*[0-9]{1,2}[ \t]?(?=\(?[a-h][.)](?=\s|$))")
# "…and its length is " then "10. Find its width.": the line before runs on to a number, no label.
_RUNS_ON = re.compile(
    r"\b(?:is|are|was|of|to|at|by|for|from|with|and|than|equals?|about|the|a|in)\s*\Z"
    r"|(?<![=+\-*/])[=+\-*/]\s*\Z",
    re.IGNORECASE,
)
_BLANK_LINE = re.compile(r"\n[ \t]*\n")
_ROMAN = {
    numeral: value
    for value, numeral in enumerate(
        "i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi xvii xviii xix xx".split(), start=1
    )
}
# "i" to "xx", the longest first: a pattern's alternatives.
ROMAN_NUMERALS = "|".join(sorted(_ROMAN, key=len, reverse=True))


@dataclass(frozen=True, slots=True)
class OutlineItem:
    """One labelled question: its label as written ("2", "b", "iv"; a mistyped one as the
    label it stands for), its words without the
    label, its parts' included, and the parts under it."""

    label: str
    text: str
    parts: tuple[OutlineItem, ...] = ()


@dataclass(frozen=True, slots=True)
class QuestionOutline:
    # What stands before the first label.
    context: str
    items: tuple[OutlineItem, ...]
    # What stands below the last question and is no part of it: "Which of these is hardest?".
    after: str = ""


@dataclass(slots=True)
class _Label:
    name: str
    start: int
    end: int
    at_line: bool
    depth: int = 0
    # The line before does not end there ("… its length is"): a label only if next in its run.
    runs_on: bool = False
    # The line before ends a sentence, or there is none.
    after_an_end: bool = False


@dataclass(slots=True)
class _Run:
    style: _Style
    last: int


@dataclass(slots=True)
class _Runs:
    """The runs open at a label, outermost first."""

    open: list[_Run] = field(default_factory=list)

    def place(self, label: _Label, after: _Label | None) -> int | None:
        """The depth ``label`` stands at, or None when it opens or continues no run. ``after``
        is the label that follows it."""
        values = _values(label.name)
        for depth in reversed(range(len(self.open))):
            if values.get(self.open[depth].style) == self.open[depth].last + 1:
                return self._continue(depth, self.open[depth].last + 1)
        if label.runs_on and self.open:
            return None
        if label.at_line and self._stands_for_the_missing(after):
            label.name = _written(self.open[-1].style, self.open[-1].last + 1)
            return self._continue(len(self.open) - 1, self.open[-1].last + 1)
        styles = {run.style for run in self.open}
        for style in ("roman", "letter", "number"):
            if values.get(style) == 1 and style not in styles:
                self.open.append(_Run(style, 1))
                return len(self.open) - 1
        if not label.at_line:
            return None
        for depth in reversed(range(len(self.open))):
            value = values.get(self.open[depth].style)
            last = self.open[depth].last
            # "3." may follow "1." as typed, but "… a length that measures\n10. Find" goes on.
            near = last < value <= last + 2 if value is not None else False
            if value is not None and (
                near or (label.after_an_end and (depth == 0 or value > last))
            ):
                return self._continue(depth, value)
        if not self.open and "number" in values:
            # A worksheet's middle page: "4. … 5. …".
            self.open.append(_Run("number", values["number"]))
            return 0
        return None

    def _continue(self, depth: int, value: int) -> int:
        del self.open[depth + 1 :]
        self.open[depth].last = value
        return depth

    def _stands_for_the_missing(self, after: _Label | None) -> bool:
        """The label after this one is two past the run's last: "1, w, 3"."""
        if not self.open or after is None or not after.at_line:
            return False
        run = self.open[-1]
        return _values(after.name).get(run.style) == run.last + 2


def _values(name: str) -> dict[_Style, int]:
    """What ``name`` counts as in each style: "i" is the first numeral and the ninth letter."""
    if name.isdigit():
        return {"number": int(name)}
    lowered = name.lower()
    values: dict[_Style, int] = {}
    if len(lowered) == 1:
        values["letter"] = ord(lowered) - ord("a") + 1
    if lowered in _ROMAN:
        values["roman"] = _ROMAN[lowered]
    return values


def _written(style: _Style, value: int) -> str:
    if style == "number":
        return str(value)
    if style == "letter":
        return chr(ord("a") + value - 1)
    return next((numeral for numeral, at in _ROMAN.items() if at == value), str(value))


def _labels(text: str) -> list[_Label]:
    """Every place a label may stand, in order."""
    found: dict[int, _Label] = {}
    for match in _AT_LINE.finditer(text):
        if match["outer"]:
            split = match.end("outer")
            found[match.start()] = _Label(match["outer"], match.start(), split, True)
            found[split] = _Label(match["inner"], split, match.end(), True)
        else:
            name = match["asked"] or match["short"] or match["name"]
            before = text[max(0, match.start() - 12) : match.start()].rstrip()
            found[match.start()] = _Label(
                name,
                match.start(),
                match.end(),
                True,
                runs_on=_RUNS_ON.search(before) is not None,
                after_an_end=not before or before[-1] in ".?!:;)" or "=" in before,
            )
    taken = sorted(label.end for label in found.values())
    for match in _IN_LINE.finditer(text):
        # "1. (a) …": the part's label right after its question's is at the line's start too.
        start = match.start("name") if match["name"] else match.start()
        at = bisect_right(taken, start)
        first = at > 0 and not text[taken[at - 1] : start].strip()
        if (at < len(taken) and taken[at] == match.end()) or (
            not first and not _opens_a_question(text, start, match.end())
        ):
            continue
        found.setdefault(
            start,
            _Label(
                match["bracketed"] or match["name"] or match["asked"], start, match.end(), first
            ),
        )
    return [found[start] for start in sorted(found)]


_QUESTION_WORD = re.compile(
    r"\s*(?:What|Who|Whose|When|Where|Which|Why|How|Find|Solve|Calculate|Show|State|Define)\b"
)


def _opens_a_question(text: str, start: int, end: int) -> bool:
    """A label inside a line stands where a sentence starts: "What is 2+2? (b) …"; never
    inside one ("Find (a) the area and (b) the perimeter", "(1) Batman or (2) Superman")."""
    before = text[max(0, start - 8) : start].rstrip()
    if before[-1:] in tuple(".?!:;"):
        return True
    # "Solve these (a) What …": a word that opens a question.
    return _QUESTION_WORD.match(text, end) is not None


def _placed(labels: list[_Label]) -> list[_Label]:
    """The labels that belong to a run, each with its depth."""
    runs = _Runs()
    placed: list[_Label] = []
    for index, label in enumerate(labels):
        # "1a." repeats its question's number: "1a. … 1b. …" is one question.
        if (
            runs.open
            and label.end == (labels[index + 1].start if index + 1 < len(labels) else -1)
            and label.name.isdigit()
            and int(label.name) == runs.open[0].last
            and runs.open[0].style == "number"
        ):
            labels[index + 1].start = label.start
            continue
        after = labels[index + 1] if index + 1 < len(labels) else None
        depth = runs.place(label, after)
        if depth is not None:
            label.depth = depth
            placed.append(label)
    return placed


def _items(text: str, labels: list[_Label], depth: int, end: int) -> tuple[OutlineItem, ...]:
    """The items at ``depth`` among ``labels``, each with the deeper labels after it."""
    heads = [index for index, label in enumerate(labels) if label.depth == depth]
    if not heads:
        return ()
    items: list[OutlineItem] = []
    for head, following in zip(heads, [*heads[1:], len(labels)], strict=True):
        stop = labels[following].start if following < len(labels) else end
        label = labels[head]
        parts = _items(text, labels[head + 1 : following], depth + 1, stop)
        words = (
            _REPEATED_NUMBER.sub("", text[label.end : stop]) if parts else text[label.end : stop]
        )
        items.append(
            OutlineItem(
                label.name.lower(),
                words.strip(" \t\n*,;"),
                parts if len(parts) >= 2 else (),
            )
        )
    return tuple(items)


def question_outline(text: str) -> QuestionOutline | None:
    """``text``'s labelled questions, or None when fewer than two labels make a run."""
    labels = _placed(_labels(text))
    if not labels:
        return None
    end = _end_of_last(text, labels)
    items = _items(text, labels, 0, end)
    if len(items) < 2 or any(not item.text for item in items):
        return None
    return QuestionOutline(text[: labels[0].start].strip(" \t\n*"), items, text[end:].strip())


# A line about the whole list: "Are these right?", "Which one is hardest?", "Show each step.",
# "Thanks!".
_ABOUT_THE_LIST = re.compile(
    r"\b(?:these|them|those|each|which one|all (?:of|the|your|my)|above|every|thanks|thank you)\b",
    re.IGNORECASE,
)


# A line that opens a request of its own or says how to answer: "Also, what is the capital of
# Peru?", "Give the answers in degrees".
_ONE_MORE = re.compile(
    r"\n[ \t]*(?:please )?(?:also|and|plus|another|one more|then|give|show|express|round|leave|"
    r"write|translate|explain|answer|use|take|assume|work)\b",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"[.?!][\"')\]*]*\Z")


def _end_of_last(text: str, labels: list[_Label]) -> int:
    """Where the last question ends: with its line, when every other is one line; at a blank
    line, when none stands inside the others; at a line about the whole list or one more
    request; else with the message."""
    last = labels[-1].end
    others = [text[a.end : b.start].strip() for a, b in pairwise(labels)]
    first = text.find("\n", last)
    if first >= 0 and text[last:first].strip() and not any("\n" in other for other in others):
        # A line with no end where the others have one runs on to the next.
        ended = _SENTENCE_END.search(text[last:first].rstrip()) is not None
        if ended or not all(map(_SENTENCE_END.search, others)):
            return first
    blank = _BLANK_LINE.search(text, last)
    if blank and text[last : blank.start()].strip() and not any(map(_BLANK_LINE.search, others)):
        return blank.start()
    line = text.find("\n", last)
    while line >= 0:
        following = text.find("\n", line + 1)
        words = text[line : following if following >= 0 else len(text)]
        if _ABOUT_THE_LIST.search(words) or _ONE_MORE.match(words):
            return line
        line = following
    return len(text)
