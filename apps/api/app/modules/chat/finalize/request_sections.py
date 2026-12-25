"""A worksheet's reply, question by question.

Each question is answered in a section of its own (``prompt_constants.multi_part``) and solved
on its own (``services.subjects.dispatch``). A subject's fence check holds a whole reply to one
result: over a worksheet it put question 1's answers under question 2 (2026-12-25). Here each
section is held to its own question's result, a section nothing solved gets its answer in a
card like the others, and every heading opens with the question's own label.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.core import sympy_executor
from app.modules.chat.prompt_constants.multi_part import answered_parts
from app.modules.turn_reading.plan import TurnPart, TurnPlan
from app.modules.turn_reading.turn import current_turn_reading
from app.services.solving import VerifiedSolveBlock
from app.services.subjects.registry import fence_owner
from app.services.text.md_fence_scan import iter_fences, line_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

logger = logging.getLogger(__name__)

_HEADING = re.compile(r"^(?P<marks>#{2,3})\s+(?P<title>\S.*)$")
# "1. Speed", "Question 2: Force", "Q2 Force", "(b) Energy", "**3.** Work": a label the
# heading opens with.
_TITLE_LABEL = re.compile(
    r"^\**(?:(?:question|problem|part|q)\s*\(?(?P<asked>\d{1,2}|[a-z]|[ivx]{1,5})"
    r"(?:[.):]+\**|\**\s*[-\u2013\u2014]|\**(?=\s|$))"
    r"|\(?(?P<label>\d{1,2}|[a-z]|[ivx]{1,5})(?:[.):]+\**|\**$))\s*",
    re.IGNORECASE,
)
_RULE = re.compile(r"[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*")
# Pictures only a solver may put under a question.
_SOLVER_PICTURES = frozenset({"simulation", "graph"})


@dataclass(frozen=True, slots=True)
class _Section:
    # The plan's part it answers.
    part: int
    start: int
    end: int


def worksheet_plan(state: FinalizeState) -> TurnPlan | None:
    """The turn's plan when its message is a worksheet, as the turn read it."""
    reading = current_turn_reading()
    if reading is None or reading.text != getattr(state.ctx, "user_message_content", None):
        return None
    return reading.plan if reading.plan.worksheet else None


def worksheet_parts(state: FinalizeState) -> tuple[TurnPart, ...]:
    """The turn's labelled questions; none when its message is no worksheet."""
    plan = worksheet_plan(state)
    return plan.parts if plan is not None else ()


def title_label(title: str) -> str:
    """The label ``title`` opens with, "" for none."""
    label = _TITLE_LABEL.match(title)
    return (label["asked"] or label["label"]).lower() if label else ""


def _sections(text: str, state: FinalizeState) -> list[_Section]:
    """The section answering each question: by the label its heading opens with, or in order
    when there is one heading for each and no label says otherwise; none when the reply is not
    laid out by question. A title above them may stand at a level of its own."""
    plan = worksheet_plan(state)
    if plan is None:
        return []
    headings: list[tuple[int, str, str]] = []
    at = 0
    for line, fence in zip(text.split("\n"), line_fences(text), strict=True):
        heading = _HEADING.match(line) if fence is None else None
        if heading:
            headings.append((at, heading["marks"], heading["title"]))
        at += len(line) + 1
    for marks in ("###", "##"):
        found = [(start, title) for start, level, title in headings if level == marks]
        parts = _answered(plan, [title_label(title) for _, title in found])
        if any(part is not None for part in parts):
            ends = [start for start, _ in found[1:]] + [len(text)]
            return [
                _Section(part, start, end)
                for part, (start, _), end in zip(parts, found, ends, strict=True)
                if part is not None
            ]
    return []


def _answered(plan: TurnPlan, labels: Sequence[str]) -> list[int | None]:
    """The part each heading answers, given the label it opens with; empty when they do not
    say. A heading with no label beside every question's own is no question's ("Summary")."""
    asked = answered_parts(plan)
    by_label = {plan.parts[index].label: index for index in asked}
    if len(by_label) == len(asked):
        named = [by_label.get(label) for label in labels]
        known = [part for part in named if part is not None]
        if len(set(known)) < len(known):
            return []
        if known and (len(known) == len(asked) or None not in named):
            return list(named)
    if len(labels) == len(asked) and all(
        # "w", copied from a mistyped "1, w, 3", is no question's: its place says which it is.
        label == plan.parts[part].label or label not in by_label
        for label, part in zip(labels, asked, strict=True)
    ):
        return list(asked)
    return []


def _rewritten(text: str, sections: Sequence[_Section], new: dict[int, str]) -> str:
    """``text`` with each section in ``new`` (by its part) in its place, spaced as before."""
    for section in reversed(sections):
        if section.part in new:
            after = text[section.end :]
            gap = "\n\n" if after else ""
            text = f"{text[: section.start]}{new[section.part].strip()}{gap}{after}"
    return text


def _stands_as_a_title(lines: Sequence[str], at: int) -> bool:
    """The line is on its own and bold, or opens the reply or what follows a rule: "2. Speed is
    distance over time." in a working's list titles no question."""
    if at + 1 < len(lines) and lines[at + 1].strip():
        return False
    line = lines[at].strip()
    above = next((words for words in reversed(lines[:at]) if words.strip()), None)
    bold = line.startswith("**") and line.endswith("**")
    return bold or above is None or _RULE.fullmatch(above) is not None


def with_every_heading(text: str, plan: TurnPlan) -> str:
    """``text`` with a question's title made a heading where the model wrote it plain beside
    the others' headings ("1. Speed of the car", then "### 2. Acceleration"; 2026-12-25)."""
    lines = text.split("\n")
    outside = [fence is None for fence in line_fences(text)]
    named = [
        title_label(line.removeprefix("### ")) if clear and line.startswith("### ") else ""
        for line, clear in zip(lines, outside, strict=True)
    ]
    order = [plan.parts[index].label for index in answered_parts(plan)]
    headed = {label: named.index(label) for label in order if label in named}
    if len(headed) < 2:
        return text
    for place, label in enumerate(order):
        if label in headed:
            continue
        start = max((headed[other] + 1 for other in order[:place] if other in headed), default=0)
        stop = min(
            (headed[other] for other in order[place:] if other in headed), default=len(lines)
        )
        for at in range(start, stop):
            if outside[at] and _stands_as_a_title(lines, at) and title_label(lines[at]) == label:
                lines[at] = f"### {lines[at].replace('**', '')}"
                headed[label] = at
                break
    return "\n".join(lines)


async def check_question_sections(state: FinalizeState) -> str:
    """Each section held to its own question's verified result: its card and its pictures."""
    plan = worksheet_plan(state)
    if plan is None or state.server_text:
        return state.text
    text = with_every_heading(state.text, plan)
    verified = state.ctx.verified_subject
    if verified is None or not verified.solved_questions:
        return text
    sections = _sections(text, state)
    if not sections:
        # No result can be told to be a question's: none is claimed, and no picture is shown.
        return _without_pictures(text)
    # A reply cut off is still writing its last section.
    writing = sections[-1].part if state.was_cancelled else None
    blocks = dict(zip(verified.solved_questions, verified.question_parts, strict=True))
    ends = time.monotonic() + _CHECKS_TIMEOUTS * state.settings.stem_solve_timeout_seconds
    new: dict[int, str] = {}
    for section in sections:
        body, rule = without_rule(text[section.start : section.end])
        if section.part in blocks and section.part != writing:
            question = plan.parts[section.part].text
            left = max(0.0, ends - time.monotonic())
            try:
                body = await _checked(state, body, blocks[section.part], question, left)
            except TimeoutError:
                logger.warning("worksheet check timed out; keeping the section as written")
                body = _without_pictures(body)
        else:
            body = _without_pictures(body)
        new[section.part] = f"{body.rstrip()}{rule}"
    return _rewritten(text, sections, new)


# Every section's check together may take this many solves' time.
_CHECKS_TIMEOUTS = 2


def _without_pictures(text: str) -> str:
    """``text`` without the pictures only a solver draws, where none solved the question."""
    drawn = [fence for fence in iter_fences(text) if fence.lang in _SOLVER_PICTURES]
    for fence in reversed(drawn):
        text = f"{text[: fence.start].rstrip()}\n\n{text[fence.end :].lstrip()}"
    return text


_RULE_AT_END = re.compile(r"\n[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*\s*\Z")


def without_rule(section: str) -> tuple[str, str]:
    """The section without the rule that closes it, which the next section follows."""
    body = section.rstrip()
    rule = _RULE_AT_END.search(body)
    return (body[: rule.start()], "\n\n---") if rule else (body, "")


async def _checked(
    state: FinalizeState, section: str, block: VerifiedSolveBlock, question: str, seconds: float
) -> str:
    owner = fence_owner(block)
    if owner.name != "math":
        return owner.fence.check(section, block, True, question)
    if not state.deps.math_fence.needs_check(section, block):
        return section
    return await sympy_executor.run_sympy(
        state.deps.math_fence.check,
        section,
        block,
        True,
        question,
        timeout=min(seconds, state.settings.stem_solve_timeout_seconds),
    )


def map_question_sections(
    state: FinalizeState, rewrite: Callable[[str, TurnPart, VerifiedSolveBlock | None], str]
) -> str:
    """``rewrite`` over each question's section on its own, with the question and the result
    that solved it, if one did."""
    parts = worksheet_parts(state)
    verified = state.ctx.verified_subject
    blocks = (
        dict(zip(verified.solved_questions, verified.question_parts, strict=True))
        if verified is not None and verified.solved_questions
        else {}
    )
    sections = _sections(state.text, state)
    new = {}
    for section in sections:
        body, rule = without_rule(state.text[section.start : section.end])
        new[section.part] = (
            f"{rewrite(body, parts[section.part], blocks.get(section.part)).rstrip()}{rule}"
        )
    return _rewritten(state.text, sections, new)


def label_sections(state: FinalizeState, text: str) -> str:
    """Each section's heading under its question's own label: "### 3. Energy lost"."""
    parts = worksheet_parts(state)
    if not parts:
        return text
    for section in reversed(_sections(text, state)):
        line, newline, rest = text[section.start :].partition("\n")
        heading = _HEADING.match(line)
        if heading is None:
            continue
        title = _TITLE_LABEL.sub("", heading["title"], count=1).strip()
        if title.count("**") % 2 or (title.startswith("**") and title.endswith("**")):
            title = title.replace("**", "")
        label = parts[section.part].shown_label
        headed = f"{heading['marks']} {label} {title}".rstrip()
        text = f"{text[: section.start]}{headed}{newline}{rest}"
    return text
