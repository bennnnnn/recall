"""No question of a worksheet left out in silence.

The reply is held to the questions the message lists: a section missing, empty, cut off by the
length limit or short of one of its question's own parts is asked for once more, those
questions alone, of the reply's model, and its answers take their place among the others.
What is still open, and the questions past the most one reply answers, the reply names, and
offers to go on with. It runs before the finalize passes, so what it adds is cleaned and
checked as the rest of the reply is.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Coroutine, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.core.loop_budget import LoopBudgetExceeded, bounded, budget_for, within_budget
from app.modules.chat.control_tokens import strip_control_tokens
from app.modules.chat.finalize.request_sections import (
    title_label,
    with_every_heading,
    without_rule,
    worksheet_plan,
)
from app.modules.chat.generic_closer import drop_generic_closer
from app.modules.chat.open_questions import open_questions_line
from app.modules.chat.prompt_constants.multi_part import answered_parts, missing_answers_note
from app.modules.chat.reply_language import plain_language
from app.modules.chat.transport.stream_status import announced_if_slow
from app.modules.chat.worked.worked_language import layout_language
from app.modules.turn_reading.plan import TurnPlan, shown_label
from app.services.stem.question_parts import part_labels
from app.services.text.md_fence_scan import iter_fences, line_fences, without_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

logger = logging.getLogger(__name__)

_HEADING = re.compile(r"^#{2,3}\s+(?P<title>\S.*)$")
# What stops a model reply short of its end (``transport.stream_paths``).
_ENDED = frozenset({None, "", "stop", "end_turn"})
# Blocks the stream lays out as they are written: written here, they would show as source.
_STREAM_BLOCKS = frozenset({"worked", "draw"})


# How soon a Stop during the extra call is seen.
_STOP_SEEN_SECONDS = 0.25


@dataclass(frozen=True, slots=True)
class _Answer:
    # The plan's part it answers.
    part: int
    text: str


@dataclass(frozen=True, slots=True)
class _Laid:
    """A reply by question: what stands before the first answer, then each answer."""

    lead: str
    answers: tuple[_Answer, ...]
    ruled: bool


def _laid_out(text: str, plan: TurnPlan) -> _Laid | None:
    """``text`` cut at each label that opens an answer: its headings, or, in a reply with no
    headings, its numbered lines. None when it names no question or one twice, which says
    nothing about what is missing."""
    asked = answered_parts(plan)
    by_label = {plan.parts[index].label: index for index in asked}
    if len(by_label) < len(asked):
        return None
    lines = text.split("\n")
    outside = [fence is None for fence in line_fences(text)]
    headings = [
        _HEADING.match(line) if clear else None for line, clear in zip(lines, outside, strict=True)
    ]
    if any(headings):
        titles = [heading["title"] if heading else "" for heading in headings]
    else:
        titles = [line if clear else "" for line, clear in zip(lines, outside, strict=True)]
    labels = _in_place(
        [(at, label) for at, title in enumerate(titles) if (label := title_label(title))],
        list(by_label),
    )
    starts = [(at, by_label[label]) for at, label in labels if label in by_label]
    parts = [part for _, part in starts]
    if not parts or len(set(parts)) < len(parts):
        return None
    ends = [at for at, _ in starts[1:]] + [len(lines)]
    answers = []
    ruled = False
    for (at, part), end in zip(starts, ends, strict=True):
        body, rule = without_rule("\n".join(lines[at:end]))
        ruled = ruled or bool(rule)
        answers.append(_Answer(part, body.strip()))
    return _Laid("\n".join(lines[: starts[0][0]]).strip(), tuple(answers), ruled)


def _in_place(found: Sequence[tuple[int, str]], asked: Sequence[str]) -> list[tuple[int, str]]:
    """The labels ``found``, one no question has ("w", copied from a mistyped "1, w, 3") read
    as the question between its neighbours'."""
    labels = [label for _, label in found]
    for index, label in enumerate(labels):
        if label in asked:
            continue
        place = asked.index(labels[index - 1]) + 1 if index and labels[index - 1] in asked else 0
        # The last label may be an answer's own part ("a) Neon and argon"): it names no question.
        if (index == 0 or place) and asked[place + 1 : place + 2] == labels[index + 1 : index + 2]:
            labels[index] = asked[place] if place + 1 < len(asked) else label
    return [(at, label) for (at, _), label in zip(found, labels, strict=True)]


def _is_short(answer: _Answer, question: str) -> bool:
    """The answer is only its heading, or answers some of its question's own parts and not
    others; one that names none of them may answer them in prose."""
    heading, _, body = answer.text.partition("\n")
    if _HEADING.match(heading) and not body.strip():
        return True
    parts = [label.name for label in part_labels(question)]
    # At a line's start: "the acceleration a." and "f(a)" name no part.
    named = [
        bool(re.search(rf"^[\s>*#-]*\(?{re.escape(part)}[.)]", body, re.MULTILINE))
        for part in parts
    ]
    return len(parts) > 1 and any(named) and not all(named)


def _missing(laid: _Laid, plan: TurnPlan) -> tuple[int, ...]:
    whole = {
        answer.part
        for answer in laid.answers
        if not _is_short(answer, plan.parts[answer.part].text)
    }
    return tuple(index for index in answered_parts(plan) if index not in whole)


def _joined(laid: _Laid, added: Sequence[_Answer]) -> str:
    """The reply with each added answer in its question's place."""
    new = {answer.part: answer.text for answer in added}
    answers = [_Answer(a.part, new.pop(a.part, a.text)) for a in laid.answers]
    if answers and any(part > answers[-1].part for part in new):
        # "Hope this helps!" closed the reply, and would stand in its middle.
        answers[-1] = _Answer(answers[-1].part, drop_generic_closer(answers[-1].text).rstrip())
    for part in sorted(new):
        at = next((i for i, answer in enumerate(answers) if answer.part > part), len(answers))
        answers.insert(at, _Answer(part, new[part]))
    between = "\n\n---\n\n" if laid.ruled else "\n\n"
    body = between.join(answer.text for answer in answers)
    return f"{laid.lead}\n\n{body}" if laid.lead else body


async def _finished(call: Coroutine[Any, Any, None], state: FinalizeState) -> bool:
    """Run ``call``; False when its time limit or the user's Stop came first. A Stop is seen
    while the model is still silent too: it never waits for answers no longer wanted."""
    stopped = state.should_cancel or (lambda: False)
    task = asyncio.ensure_future(within_budget(call))
    ends = time.monotonic() + state.settings.missing_answers_timeout_seconds
    try:
        while not task.done() and not stopped() and time.monotonic() < ends:
            await asyncio.wait([task], timeout=min(_STOP_SEEN_SECONDS, ends - time.monotonic()))
        if task.done():
            task.result()
        return task.done()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.wait([task])


async def _written(
    state: FinalizeState, laid: _Laid, plan: TurnPlan, missing: Sequence[int]
) -> tuple[str, bool]:
    """What the reply's model writes for the ``missing`` questions, asked in the turn's own
    prompt so it has every verified result; and whether it wrote to its end."""
    ctx = state.ctx
    messages = [
        *ctx.prompt_messages,
        {"role": "assistant", "content": _joined(laid, ()) or "(no answer yet)"},
        {"role": "user", "content": missing_answers_note([plan.parts[i] for i in missing])},
    ]
    meta: dict[str, str] = {}
    tokens: list[str] = []

    async def write() -> None:
        async for token in state.deps.llm.stream_chat_completion(
            settings=state.settings,
            model_alias=ctx.model,
            messages=messages,
            max_tokens=ctx.max_output_tokens,
            usage=state.usage,
            fallback_aliases=ctx.fallback_models,
            stream_meta=meta,
            thinking=ctx.thinking,
        ):
            tokens.append(token)

    ended = await _finished(write(), state)
    if state.should_cancel is not None and state.should_cancel():
        return "", False
    ended = ended and meta.get("finish_reason") in _ENDED
    return strip_control_tokens("".join(tokens), ctx.user_message_content or ""), ended


async def completed_reply(state: FinalizeState) -> str:
    """The reply with the worksheet questions it left out answered; as it is when that fails."""
    try:
        with budget_for(state.loop_budget):
            return await bounded(answer_missing_questions(state), budget=state.loop_budget)
    except (Exception, LoopBudgetExceeded):
        logger.exception("worksheet answers failed; keeping the reply as written")
        return state.text


async def answer_missing_questions(state: FinalizeState) -> str:
    """The reply with every question it left out answered in its place."""
    plan = worksheet_plan(state)
    if plan is None or state.server_text or state.was_cancelled:
        return state.text
    laid = _laid_out(with_every_heading(state.text, plan), plan)
    if laid is None:
        return state.text
    if state.cut_off:
        # The answer it was writing when it ran out of room.
        laid = _Laid(laid.lead, laid.answers[:-1], laid.ruled)
    missing = _missing(laid, plan)
    if not missing:
        return state.text
    # Said at the end unless answered below: a call that fails leaves them open.
    state.open_questions = tuple(plan.parts[index].shown_label for index in missing)
    written, ended = await announced_if_slow(
        _written(state, laid, plan, missing), state.on_status, "composing", then="finishing"
    )
    found = _laid_out(with_every_heading(written, plan), plan)
    answers = list(found.answers) if found is not None else []
    if not ended:
        answers = answers[:-1]
    added = [
        answer
        for answer in answers
        if answer.part in missing
        and not any(fence.lang in _STREAM_BLOCKS for fence in iter_fences(answer.text))
        and not _is_short(answer, plan.parts[answer.part].text)
    ]
    answered = {answer.part for answer in added}
    left = tuple(index for index in missing if index not in answered)
    if ended and not state.cut_off and found is not None:
        # Written to its end with a question left out: the model found it answered above. One
        # it tried and could not be used is still open.
        tried = {answer.part for answer in answers}
        left = tuple(index for index in left if index in tried)
    logger.info(
        "worksheet: %d of %d answers missing, %d added", len(missing), len(plan.parts), len(added)
    )
    state.open_questions = tuple(plan.parts[index].shown_label for index in left)
    if state.cut_off and not left and state.outcome is not None:
        state.outcome.completion = None
    return _joined(laid, added) if added else state.text


def name_open_questions(state: FinalizeState) -> str:
    """Pass entry: the reply names the questions it did not answer, and offers to."""
    plan = worksheet_plan(state)
    if plan is None or state.was_cancelled:
        return state.text
    # The model may have gone on past the most it was asked for; a reply cut off was still
    # writing its last.
    written = [
        title_label(line.lstrip("# "))
        for line, fence in zip(state.text.split("\n"), line_fences(state.text), strict=True)
        if fence is None
    ]
    done = [label for label in plan.left_over if label in written]
    if state.cut_off:
        done = done[:-1]
    left_over = [shown_label(label) for label in plan.left_over if label not in done]
    language = plain_language(without_fences(state.text)) or layout_language(state.ctx)
    line = open_questions_line(state.open_questions, left_over, language)
    state.open_questions = (*state.open_questions, *left_over)
    return f"{state.text.rstrip()}\n\n{line}" if line else state.text
