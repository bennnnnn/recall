"""Every label and value in a chart's reading is the user's own, paired as they paired them.

The read copies; it never works anything out. A chart is drawn only when each category it
names is written in the user's message, each number is a number written there, and each
number belongs to its category the way the message writes it: all "Jan 10, Feb 12" (the
number after its label) or all "10 in Jan, 12 in Feb" (the number before it), never a mix,
never one number twice. A histogram's values are the whole run of numbers the user listed,
in order, none left out and none added. Anything else draws nothing.

One numbering is the server's own: a line or bars over a list the user wrote with no names
("my quiz scores were 72, 78, 85, 81 and 90") is drawn with its points numbered 1 to n in the
order written, when the read counted the list too and its values are the whole list
(``numbered_points``); never a pie, never over names or x values the user wrote.

One sum is the server's own too: a bar or pie category the user gives the rest of a total to
("i make about 640 a month … food 160, phone 45, going out 120, spotify 6, rest goes to the
car fund") is the total they wrote, less every other category. The read marks the category
``REST`` and copies the total, and never works it out. Drawn as nothing, the reply still said
"Here's your monthly budget as a chart" (jordan#46, #48, round-2 chat test, 2026-12-06). A
model's own chart that wrote such a sum is not drawn: nothing says which of its categories
the user gave the rest to (review, #2880).
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass

from app.modules.charts.request import ChartRequest

# A number as people type one in data: "1,200", "-3.5", "45%", "$12".
_NUMBER = re.compile(
    r"(?<![\w.])(?P<minus>-|\u2212)?\$?(?P<digits>\d{1,3}(?:,\d{3})+|\d+)"
    r"(?P<frac>\.\d+)?%?(?![\w])"
)
# What may stand between the numbers of a histogram's list.
# Its runs of blanks read once, whole (quadratic otherwise, the regex scan of 2026-12-14).
_LIST_GAP = re.compile(r"^(?:\s*+[,;/|]\s*|\s+|\s*+,?\s*+and\s+)$", re.IGNORECASE)
# What counts as a label's own spelling: case and runs of spaces aside.
_SPACES = re.compile(r"\s+")
# The read's value for the category the rest of a total goes to: the server works it out.
REST = "rest"
# The kinds a rest of a total is a part of: a share, never a point in a series.
_PARTS = frozenset({"bar", "pie"})


@dataclass(frozen=True)
class _Number:
    start: int
    end: int
    value: float
    # Written with "%": a share, never an amount to take one from (review, #2880).
    percent: bool = False


def number_value(text: str) -> float | None:
    """A value as written ("1,200", "45%", "-3.5"), or None when it is not one number."""
    match = _NUMBER.fullmatch(text.strip())
    if match is None:
        return None
    return _value(match)


def _value(match: re.Match[str]) -> float:
    number = float(match.group("digits").replace(",", "") + (match.group("frac") or ""))
    return -number if match.group("minus") else number


def _numbers(text: str) -> list[_Number]:
    return [
        _Number(m.start(), m.end(), _value(m), m.group().endswith("%"))
        for m in _NUMBER.finditer(text)
    ]


def _occurrences(text: str, label: str) -> list[tuple[int, int]]:
    """Where the label is written, as a whole word or phrase, case aside."""
    words = [re.escape(word) for word in label.split()]
    if not words:
        return []
    pattern = re.compile(r"(?<!\w)" + r"\s+".join(words) + r"(?!\w)", re.IGNORECASE)
    return [(m.start(), m.end()) for m in pattern.finditer(text)]


def grounded_points(request: ChartRequest, text: str) -> list[tuple[str, float]] | None:
    """The chart's (label, value) pairs when every one is the user's, else None."""
    points = request.points
    labels = [_SPACES.sub(" ", point.label).strip() for point in points]
    rests = [at for at, point in enumerate(points) if point.value.strip().lower() == REST]
    values = [None if at in rests else number_value(p.value) for at, p in enumerate(points)]
    if len(points) < 2 or len(rests) > 1 or not all(labels):
        return None
    if any(v is None for at, v in enumerate(values) if at not in rests):
        return None
    if len({label.lower() for label in labels}) != len(labels):
        return None
    spans = {label: _occurrences(text, label) for label in labels}
    if any(not found for found in spans.values()):
        return None
    # A number inside a label ("2019", "Q1") is the label's, not a value.
    taken = [span for found in spans.values() for span in found]
    numbers = [n for n in _numbers(text) if not any(s <= n.start < e for s, e in taken)]
    if rests:
        total = number_value(request.total)
        if request.kind not in _PARTS or total is None:
            return None
        return _with_rest(rests[0], labels, values, spans, numbers, total)
    for after in (True, False):
        paired = _pair(labels, values, spans, numbers, after=after)
        if paired is not None and _whole_and_in_order(paired[1], numbers):
            return paired[0]
    return None


def _with_rest(
    at: int,
    labels: list[str],
    values: list[float | None],
    spans: dict[str, list[tuple[int, int]]],
    numbers: list[_Number],
    total: float,
) -> list[tuple[str, float]] | None:
    """The pairs with ``labels[at]`` given the rest of the user's ``total``: every other
    category paired as written, in order, and the total the read names written in the message,
    taken by no category, every other number left a year, and a positive rest. None when any
    of these fails, and when:

    - the total is written beside the category itself, on either side: its own number
      ("savings 2000, rent 1200, food 400", "the rest, 2000, goes to savings");
    - the total and the parts are not all amounts or all shares ("income 3000, rent 40%, food
      20%": 40 and 20 are no amounts to take from 3000; review, #2880).

    The read names the total, so a number that is something else ("a 10000 trip") is none
    unless the read takes it for one, and an income of 2000 is no year (review, #2880)."""
    others = [pair for i, pair in enumerate(zip(labels, values, strict=True)) if i != at]
    if not others:
        return None
    edges = sorted(edge for found in spans.values() for span in found for edge in span)
    own = {
        n.start
        for start, end in spans[labels[at]]
        for side in (True, False)
        if (n := _neighbour(numbers, edges, start, end, after=side)) is not None
    }
    for after in (True, False):
        paired = _pair([o[0] for o in others], [o[1] for o in others], spans, numbers, after=after)
        if paired is None or paired[1] != sorted(paired[1]):
            continue
        used = set(paired[1])
        left = [n for n in numbers if n.start not in used]
        written = [n for n in left if n.value == total and n.start not in own]
        if len(written) != 1 or not all(_a_year(n) for n in left if n is not written[0]):
            continue
        shares = {n.percent for n in numbers if n.start in used} | {written[0].percent}
        if len(shares) != 1:
            return None
        rest = round(total - sum(value for _label, value in paired[0]), 6)
        if rest <= 0:
            return None
        pairs = list(paired[0])
        pairs.insert(at, (labels[at], rest))
        return pairs
    return None


def _a_year(number: _Number) -> bool:
    return number.value.is_integer() and 1900 <= number.value <= 2099


def _whole_and_in_order(used: list[int], numbers: list[_Number]) -> bool:
    """The reading is the user's whole list, in their order: every number they wrote is one
    category's, read in the order written. "rent 1200, food 400, transport 150" read as rent
    and food alone drew two slices of the wrong sizes, and "Jan, Feb, Mar" read backwards a
    line in the wrong order (review, 2026-11-14). A year on its own ("my 2024 spending") is no
    value; any other number left over means the list was not read whole."""
    if used != sorted(used):
        return False
    claimed = set(used)
    return all(_a_year(n) for n in numbers if n.start not in claimed)


def _pair(
    labels: list[str],
    values: list[float | None],
    spans: dict[str, list[tuple[int, int]]],
    numbers: list[_Number],
    *,
    after: bool,
) -> tuple[list[tuple[str, float]], list[int]] | None:
    """Each label with the number written next to it on one side, every pair agreeing with
    the reading, no number used twice, and where each number is; None when any does not."""
    edges = sorted(edge for found in spans.values() for span in found for edge in span)
    used: list[int] = []
    pairs: list[tuple[str, float]] = []
    for label, value in zip(labels, values, strict=True):
        match = None
        for start, end in spans[label]:
            neighbour = _neighbour(numbers, edges, start, end, after=after)
            if neighbour is not None and neighbour.value == value and neighbour.start not in used:
                match = neighbour
                break
        if match is None or value is None:
            return None
        used.append(match.start)
        pairs.append((label, value))
    return pairs, used


def _neighbour(
    numbers: list[_Number], edges: list[int], start: int, end: int, *, after: bool
) -> _Number | None:
    """The first number after the label (or the last before it), with no other label
    between them. ``numbers`` and ``edges`` are in text order: each is found by bisection,
    so a long list is not scanned once per label."""
    if after:
        index = bisect.bisect_left(numbers, end, key=lambda n: n.start)
        if index == len(numbers):
            return None
        found = numbers[index]
        blocked = bisect.bisect_right(edges, end)
        return None if blocked < len(edges) and edges[blocked] <= found.start else found
    index = bisect.bisect_right(numbers, start, key=lambda n: n.end) - 1
    if index < 0:
        return None
    found = numbers[index]
    blocked = bisect.bisect_left(edges, found.end)
    return None if blocked < len(edges) and edges[blocked] < start else found


# A line or bars over a list with no names, the shortest that is a series.
_NUMBERED_MIN = 3
# A list of words the user wrote: names joined by commas, "and" or "&" ("Monday, Wednesday
# and Tuesday", "food, rent and fun"); each name a word or two.
_NAME = r"[^\W\d_][\w'-]*(?: [^\W\d_][\w'-]*)?"
# From a word's first letter: a search from each later one read the rest of a long word again
# (quadratic, the regex scan of 2026-12-14).
_WORD_LIST = re.compile(
    rf"(?<![^\W\d_])(?:{_NAME}(?:, ?{_NAME})*(?:,? (?:and|&) {_NAME})|{_NAME}(?:, ?{_NAME})+)"
)
_LIST_JOIN = re.compile(r",? (?:and|&) |, ?")


def _items(found: str) -> list[str]:
    """The names of a word list, its joins taken out."""
    return [item for item in _LIST_JOIN.split(found) if item]


# A label that counts: an optional name, then its place ("quiz 3", "3").
_COUNTED = re.compile(r"(?P<stem>[^\d]*?)\s*(?P<place>\d+)")


def _counted(labels: list[str]) -> bool:
    """The labels count the list from 1, under one name or none ("quiz 1".."quiz 5")."""
    found = [_COUNTED.fullmatch(label) for label in labels]
    if any(match is None for match in found):
        return False
    stems = {match.group("stem").strip().lower() for match in found if match is not None}
    places = [int(match.group("place")) for match in found if match is not None]
    return len(stems) == 1 and places == list(range(1, len(labels) + 1))


def numbered_points(request: ChartRequest, text: str) -> list[tuple[str, float]] | None:
    """A line or bars over a list the user wrote with no names ("my quiz scores were 72, 78,
    85, 81 and 90"): the points numbered 1 to n in the order written, when the reading's
    values are that whole list. The read named them ("quiz 1"), words the user never wrote,
    so nothing was drawn under "can u make a chart so i can see if im improving" (QA chat,
    2026-12-09); the order is the user's, and the server numbers it. Never a pie: a slice
    is a share of something named; never over the user's own names or a second list."""
    values = [number_value(point.value) for point in request.points]
    if request.kind not in {"bar", "line"} or len(values) < _NUMBERED_MIN:
        return None
    if any(value is None for value in values):
        return None
    # The read numbered them too ("quiz 1".."quiz 5", "1".."5"): names it made up ("Food
    # exp") or numbers the user wrote for the points ("at t = 0, 2, 4, 6 s") are not a
    # count of the list, and the user's own are theirs to pair (review of the fix).
    labels = [_SPACES.sub(" ", point.label).strip() for point in request.points]
    if not _counted(labels) or any(_occurrences(text, label) for label in labels):
        return None
    # Names the user wrote as a list of their own ("on Monday, Wednesday and Tuesday") are the
    # points' too, in their order: never numbered over (review of #2979).
    if any(len(_items(found.group())) == len(labels) for found in _WORD_LIST.finditer(text)):
        return None
    if not the_whole_list([value for value in values if value is not None], text):
        return None
    return [(str(at), value) for at, value in enumerate(values, start=1) if value is not None]


def the_whole_list(values: list[float], text: str) -> bool:
    """``values`` are the one list the user wrote, in order, and every number in ``text``.
    No other number: "72, 78, 85, 81 & 90" read without the 90, or "500, 800, 1200, then 2000
    by june" without the 2000, is not the whole list, and nothing pins a list with no names to
    its end as a name does, so a year-like number is no exception (review of #2979)."""
    numbers = _numbers(text)
    lists = [run for run in _runs(text, numbers) if len(run) > 1]
    matched = [run for run in lists if [n.value for n in run] == values]
    return len(matched) == 1 and len(lists) == 1 and len(numbers) == len(matched[0])


def grounded_values(request: ChartRequest, text: str) -> list[float] | None:
    """A histogram's values when they are exactly a list of numbers the user wrote: the
    whole list, in order. A value missing or added draws a wrong histogram, so none."""
    values = [number_value(value) for value in request.values]
    if len(values) < 5 or any(v is None for v in values):
        return None
    numbers = _numbers(text)
    for run in _runs(text, numbers):
        if [n.value for n in run] == values:
            return [n.value for n in run]
    return None


def _runs(text: str, numbers: list[_Number]) -> list[list[_Number]]:
    """The lists of numbers the text writes: numbers with only commas, spaces or "and"
    between them."""
    runs: list[list[_Number]] = []
    for number in numbers:
        if runs and _LIST_GAP.match(text[runs[-1][-1].end : number.start]):
            runs[-1].append(number)
        else:
            runs.append([number])
    return runs


def grounded_title(name: str, text: str) -> str | None:
    """An axis title the user wrote ("sales", "month"), else None: the axis goes untitled."""
    cleaned = _SPACES.sub(" ", name).strip()
    return cleaned if cleaned and _occurrences(text, cleaned) else None
