"""A worksheet's reply, question by question.

Each question is answered in a section of its own (``prompt_constants.multi_part``) and solved
on its own (``services.subjects.dispatch``). A subject's fence check holds a whole reply to one
result: over a worksheet it put question 1's answers under question 2 (2026-12-25). Here each
section is held to its own question's result, a section nothing solved gets its answer in a
card like the others, and every heading opens with the question's own label.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.core import sympy_executor
from app.modules.chat.prompt_constants.multi_part import answered_parts
from app.modules.turn_reading.plan import TurnPart, TurnPlan
from app.modules.turn_reading.turn import current_turn_reading
from app.services.solving import VerifiedSolveBlock
from app.services.subjects.registry import fence_owner
from app.services.text.md_fence_scan import line_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

_HEADING = re.compile(r"^(?P<marks>#{2,3})\s+(?P<title>\S.*)$")
# "1. Speed", "Question 2: Force", "(b) Energy", "**3.** Work": a label the heading opens with.
_TITLE_LABEL = re.compile(
    r"^\**(?:question|problem|part|q)?\s*\(?(?P<label>\d{1,2}|[a-z]|[ivx]{1,5})"
    r"(?:[.):]+\**|\**$)\s*",
    re.IGNORECASE,
)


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
    return label["label"].lower() if label else ""


def _sections(text: str, state: FinalizeState) -> list[_Section]:
    """The section answering each question: by the label its heading opens with, or in order
    when there is one for each; none when the reply is not laid out by question."""
    plan = worksheet_plan(state)
    if plan is None:
        return []
    asked = answered_parts(plan)
    found: list[tuple[int, str]] = []
    at = 0
    level = ""
    for line, fence in zip(text.split("\n"), line_fences(text), strict=True):
        heading = _HEADING.match(line) if fence is None else None
        if heading and heading["marks"] == (level or heading["marks"]):
            level = heading["marks"]
            found.append((at, heading["title"]))
        at += len(line) + 1
    by_label = {plan.parts[index].label: index for index in asked}
    labels = [title_label(title) for _, title in found]
    if len(by_label) == len(asked) and found and all(label in by_label for label in labels):
        parts = [by_label[label] for label in labels]
        if len(set(parts)) < len(parts):
            return []
    elif len(found) == len(asked):
        parts = list(asked)
    else:
        return []
    ends = [start for start, _ in found[1:]] + [len(text)]
    return [
        _Section(part, start, end) for part, (start, _), end in zip(parts, found, ends, strict=True)
    ]


def _rewritten(text: str, sections: Sequence[_Section], new: dict[int, str]) -> str:
    """``text`` with each section in ``new`` (by its part) in its place, spaced as before."""
    for section in reversed(sections):
        if section.part in new:
            after = text[section.end :]
            gap = "\n\n" if after else ""
            text = f"{text[: section.start]}{new[section.part].strip()}{gap}{after}"
    return text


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
            alone = at + 1 >= len(lines) or not lines[at + 1].strip()
            if outside[at] and alone and title_label(lines[at]) == label:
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
    # A reply cut off is still writing its last section.
    whole = sections[:-1] if state.was_cancelled else sections
    blocks = dict(zip(verified.solved_questions, verified.question_parts, strict=True))
    new: dict[int, str] = {}
    for section in whole:
        if section.part in blocks:
            body, rule = without_rule(text[section.start : section.end])
            question = plan.parts[section.part].text
            checked = await _checked(state, body, blocks[section.part], question)
            new[section.part] = f"{checked.rstrip()}{rule}"
    return _rewritten(text, sections, new)


_RULE_AT_END = re.compile(r"\n[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*\s*\Z")


def without_rule(section: str) -> tuple[str, str]:
    """The section without the rule that closes it, which the next section follows."""
    body = section.rstrip()
    rule = _RULE_AT_END.search(body)
    return (body[: rule.start()], "\n\n---") if rule else (body, "")


async def _checked(
    state: FinalizeState, section: str, block: VerifiedSolveBlock, question: str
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
        timeout=state.settings.stem_solve_timeout_seconds,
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
        label = parts[section.part].shown_label
        headed = f"{heading['marks']} {label} {title}".rstrip()
        text = f"{text[: section.start]}{headed}{newline}{rest}"
    return text
