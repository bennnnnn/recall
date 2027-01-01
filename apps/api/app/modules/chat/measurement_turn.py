"""One dataset for a turn's regression hint and teaching figure."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from app.core.config import Settings
from app.core.readings import read_off_loop
from app.modules.chat.decision.posed_read import picked, posed_started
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


async def measurement_for_turn(
    settings: Settings, ctx: StreamContext, read: TurnDecision | None, previous: list[str]
) -> Measurement | None:
    """A fresh set always supersedes history. Never guess between earlier sets."""
    measure = SUBJECT_HINTS["physics"].measurement_note
    if not measure or not read or read.subject not in {"physics", "maths"} or ctx.verified_subject:
        return None
    source = ctx.user_message_content or ""
    if not _candidate(source):
        if read.follow not in {"explain", "answer", "solve"}:
            return None
        # The figure runs alongside the answer and may get here before the
        # follow-up note. Share its already-started read without issuing another.
        if begun := posed_started(source):
            await picked(begun[1], settings.live_read_wait_seconds)
        if (resolved := followed_for_questions(ctx)) is not None:
            source = resolved.problem or ""
        elif ctx.followup_problem:
            source = ctx.followup_problem
        else:
            source = previous[0] if len(previous) == 1 else ""
        if not _candidate(source):
            return None
    note = await read_off_loop(measure, source, timeout=settings.subject_read_timeout_seconds)
    return Measurement(source, note) if note else None
