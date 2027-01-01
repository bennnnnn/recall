"""One dataset for a turn's regression hint and teaching figure."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from app.core.config import Settings
from app.core.readings import read_off_loop
from app.modules.chat.decision.posed_read import picked, posed_started, start_posed_read
from app.modules.chat.decision.referent_read import chat_before
from app.modules.chat.follow_up_read import followed_for_questions
from app.modules.chat.prompt.prompt_subjects import SUBJECT_HINTS

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep import StreamContext


class Measurement(NamedTuple):
    source: str
    note: str


def _candidate(line: str) -> bool:
    return len(line) <= 4000 and line.count(",") + line.count(";") >= 4


def start_measurement_followup(
    settings: Settings, ctx: StreamContext, read: TurnDecision | None
) -> None:
    """A confirmed follow-up can outgrow the speculative short-line gate."""
    if (
        not read
        or read.subject not in {"maths", "physics"}
        or read.follow
        not in {
            "explain",
            "answer",
            "solve",
        }
    ):
        return
    line = ctx.user_message_content or ""
    if ctx.verified_subject or _candidate(line) or posed_started(line):
        return
    recent = ctx.recent_messages or []
    history = chat_before(recent, line)
    if any(role == "user" and _candidate(text) for role, text in history):
        start_posed_read(settings, line, recent, confirmed_followup=True)


async def measurement_for_turn(
    settings: Settings, ctx: StreamContext, read: TurnDecision | None, previous: list[str]
) -> Measurement | None:
    """A fresh set always supersedes history. Never guess between earlier sets."""
    if not read or read.subject not in {"physics", "maths"} or ctx.verified_subject:
        return None
    source = ctx.user_message_content or ""
    if not _candidate(source):
        if read.follow not in {"explain", "answer", "solve"}:
            return None
        start_measurement_followup(settings, ctx, read)
        if begun := posed_started(source):
            await picked(begun[1], settings.live_read_wait_seconds)
        if (resolved := followed_for_questions(ctx)) is not None:
            source = resolved.problem or ""
        elif ctx.followup_problem:
            source = ctx.followup_problem
        else:
            source = previous[0] if len(previous) == 1 else ""
    return await measurement_from(settings, source)


async def measurement_from(settings: Settings, source: str) -> Measurement | None:
    """Read either the current dataset or a problem selected by the picture read."""
    measure = SUBJECT_HINTS["physics"].measurement_note
    if not measure or not _candidate(source):
        return None
    note = await read_off_loop(measure, source, timeout=settings.subject_read_timeout_seconds)
    return Measurement(source, note) if note else None
