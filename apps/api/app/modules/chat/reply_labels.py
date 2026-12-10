"""One "Answer" label per answer, for every subject's reply a model wrote.

A follow-up copied its history and wrote **Answer**, then ``Answer: 26.3\\,\\mathrm{N·m}``
(the value as raw LaTeX), and the card under it drew a third label. Before a subject
lands its card (``land_answer_card``), this leaves one label:

- ``**Answer**`` and, under it, ``Answer: X``: the heading over ``X``, LaTeX as maths;
- in a worked one-part reply (Required, Formula, Substitution or Steps, or a card), only
  the last label: earlier bare headings go, and an earlier ``Answer: X`` keeps only its
  value, as working. A label with new working after it, before the next one, answers a
  problem of its own and stays: a photo of problems 4 and 5 worked 4 under its Given, then
  "For **5**" in numbered steps, and lost 4's Answer heading (2026-12-09). A quiz's
  "**Answer:** 4" under each question is left alone;
- a reply in parts keeps one label per part (``**Answer (a)**``).

Code fences are left alone.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from itertools import pairwise

from app.services.stem.workout import REQUIRED_PATTERN
from app.services.text.md_fence_scan import iter_fences, line_fences

# **Answer**, **Answer:**, ## Answer, Answer: — alone on its line.
# Each run of space is read once (possessive): four plain \s* around the optional marks took
# quartic time on "answer" and a run of spaces.
_HEADING = re.compile(
    r"^\s*+(?:#{1,4}\s++)?(?:\*\*)?answer(?:\*\*)?\s*+:?\s*+(?:\*\*)?\s*+:?\s*+$", re.I
)
# Answer: X, **Answer:** X, **Answer**: X — a label and its value on one line.
_INLINE = re.compile(r"^\s*(?:\*\*)?answer\s*(?:\*\*)?\s*:\s*(?:\*\*)?\s*(?P<value>\S.*)$", re.I)
# A part's label or its answer: **(a) Range**, **Part (b): Time**, **Answer (a)**.
_PART = re.compile(
    r"^\s*(?:#{1,4}\s+)?\*\*\s*(?:part\s+\(?[a-h]\)?|\(?[a-h]\)|answer\s*\([a-h]\))", re.I
)
# ``[^\S\n]*``, not ``\s*``: from each line start ``\s*`` ran over every blank line below
# it, quadratic in a run of them, and found no heading the next line start misses.
_WORKED_HEADING = re.compile(
    rf"^[^\S\n]*\*\*(?:{REQUIRED_PATTERN}|Formula|Substitution|Steps):?\*\*", re.I | re.M
)


def _value(value: str) -> str:
    """The value as a line of its own: LaTeX written bare goes in maths."""
    text = value.strip()
    if text.endswith("**"):
        text = text[:-2].rstrip()
    return f"${text}$" if re.search(r"\\[A-Za-z]", text) and "$" not in text else text


def one_answer_label(text: str) -> str:
    """The reply with each answer labelled once (see the module docstring)."""
    lines = text.split("\n")
    outside = {number for number, fence in enumerate(line_fences(text)) if fence is None}
    labels: list[int] = []
    for number, line in enumerate(lines):
        if number not in outside:
            continue
        if _HEADING.match(line):
            labels.append(number)
            continue
        inline = _INLINE.match(line)
        if inline is None:
            continue
        previous = _previous_text(lines, number)
        if previous is not None and previous in labels and _HEADING.match(lines[previous]):
            # Under its heading, "Answer: X" is X.
            lines[number] = _value(inline.group("value"))
        else:
            labels.append(number)
    if not _is_worked(text) or any(_PART.match(lines[number]) for number in outside):
        return "\n".join(lines)
    # Each worked solution keeps its own last label: two laid-out ```worked blocks are two
    # answers, and the first lost its Answer heading, so its card (review of #2602).
    starts = sorted(number for number in outside if _GIVEN_HEADING.match(lines[number]))

    def section(number: int) -> int:
        return bisect_right(starts, number)

    # Each label against the next one only: a later label in its section follows it, and
    # working before the next one stands before every later one. Linear in the reply (one
    # finalize pass on the loop; every later label was quadratic, review of #2974).
    for number, later in pairwise(labels):
        if section(number) == section(later) and not _works_again(lines, outside, number, later):
            inline = _INLINE.match(lines[number])
            lines[number] = _value(inline.group("value")) if inline else _DROP
    return "\n".join(_without_dropped(lines))


# A worked solution's opening heading: "**Given**", as each laid-out block starts.
_GIVEN_HEADING = re.compile(r"^\s*\*\*Given:?\*\*\s*$")
# A line opening a step of working: a heading, or bold words leading their line ("**1. Expand
# the left side** — …", "**Step 2: Kinematics formula**"), or a problem's own label ("**Problem
# 5**"). Not an answer label or a check of it ("**Check**", "**Quick check**", "**Final
# answer:**"), and not a value set in bold ("**x = 4**", "**h ≈ 16.5 m**", "**Height: 16.5
# m**", "**12 apples**"): past a step's number, bold words hold no digit and no relation.
_NOT_WORKING = r"(?:[\w'\u2019-]+\s+){0,2}(?:answers?|checks?|checking|verif\w*)\b"
# A step's number: "1.", "2)", "Step 3:" ("**12 apples**" is a value, not step 12).
_STEP_NUMBER = r"(?:(?:step|part)\s+\d{1,2}[.):]?|\d{1,2}[.):])\s+"
_PROBLEM_LABEL = r"(?:problem|question|exercise|task|no\.?)\s*#?\d{1,3}\b[^*\n]*"
_WORKING_STEP = re.compile(
    rf"^\s*+(?:#{{1,4}}\s++(?!{_NOT_WORKING})\S"
    rf"|\*\*\s*+(?:{_PROBLEM_LABEL}|(?!{_NOT_WORKING})(?:{_STEP_NUMBER})?"
    r"[^\W\d_][^*=$\d≈≤≥≠<>\n]*+)\*\*)",
    re.I,
)


def _works_again(lines: list[str], outside: set[int], label: int, later: int) -> bool:
    """Whether a step of working stands between two answer labels: the later one answers
    another problem, not the earlier one's answer again."""
    return any(
        number in outside and _WORKING_STEP.match(lines[number])
        for number in range(label + 1, later)
    )


_DROP = "\x00"


def _without_dropped(lines: list[str]) -> list[str]:
    """Dropped headings out, with the blank line that followed each."""
    kept: list[str] = []
    skip_blank = False
    for line in lines:
        if line == _DROP:
            skip_blank = True
            continue
        if skip_blank and not line.strip():
            skip_blank = False
            continue
        skip_blank = False
        kept.append(line)
    return kept


def _previous_text(lines: list[str], number: int) -> int | None:
    for earlier in range(number - 1, -1, -1):
        if lines[earlier].strip():
            return earlier
    return None


def _is_worked(text: str) -> bool:
    """A worked reply: a Required, Formula, Substitution or Steps heading, or a card."""
    return _WORKED_HEADING.search(text) is not None or any(
        fence.lang == "answer" for fence in iter_fences(text)
    )
