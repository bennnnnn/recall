"""Failed background jobs: the dead-letter list ``/admin/dlq`` and ``replay_dlq.py`` read.

Shown without what a job carried: its payload holds chat text, and so may the last line
of its traceback (an error quoting its input). A traceback shows as its exception's name
and the last frame it passed through; an error the queue wrote itself (``delivered 6 times
without finishing``) as its first line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core import jobs
from app.core.jobs.admin import ERROR_ELIDED

LISTED = 50
_TRACEBACK = "Traceback (most recent call last):"
_FRAME = re.compile(r'^\s*File "([^"\n]*)", line (\d+), in ([^\n]*)$', re.MULTILINE)
# ``module.Class`` at the start of the exception line, before any ``: message``.
_EXCEPTION_NAME = re.compile(r"[A-Za-z_][\w.]*")
_APP_PATH = "/app/"
_LINE_CHARS = 120


@dataclass(frozen=True)
class DeadLetter:
    job_type: str
    failed_at: str
    error: str
    discarded: bool
    replays: str
    # The hourly pass will run it again (``jobs.replays_by_itself``); else only a replay by
    # hand does (``scripts/replay_dlq.py``).
    replays_by_itself: bool


def error_summary(error: str) -> str:
    """What failed, without the words of the failure: ``TimeoutError at
    app/background/handlers.py:88 in run`` for a traceback."""
    if not error.startswith(_TRACEBACK):
        return error.strip().split("\n", 1)[0][:_LINE_CHARS]
    frames = list(_FRAME.finditer(error))
    if not frames:
        return "an exception"
    last = frames[-1]
    # Cut after its last frame (an entry stored before the cap kept the frames): what follows
    # is part of a message, and the last frame left may be a caller's, so neither is named.
    if ERROR_ELIDED in error[last.end() :]:
        return "an exception"
    # The exception's line is the first at the margin after the last frame and its code
    # (a message running onto more lines comes after it, and is not read).
    exception_line = next(
        (line for line in error[last.end() :].splitlines() if line and not line[0].isspace()),
        "",
    )
    match = _EXCEPTION_NAME.match(exception_line)
    if match is not None and exception_line[match.end() : match.end() + 1] in ("", ":"):
        name = match.group(0)
    else:
        name = "an exception"
    path, line, function = last.groups()
    _, app_part, rest = path.rpartition(_APP_PATH)
    where = f"app/{rest}" if app_part else path.rsplit("/", 1)[-1]
    return f"{name} at {where}:{line} in {function}"


async def recent(redis: Redis, count: int = LISTED) -> list[DeadLetter]:
    """The newest ``count`` dead letters, newest first."""
    return [
        DeadLetter(
            job_type=str(entry.get("type", "")),
            failed_at=str(entry.get("failed_at", "")),
            error=error_summary(str(entry.get("error", ""))),
            discarded=entry.get("discarded") == "1",
            replays=str(entry.get("replays", "")),
            replays_by_itself=jobs.replays_by_itself(entry),
        )
        for entry in await jobs.list_dlq(redis, count=count)
    ]


async def shown(redis: Redis | None) -> list[DeadLetter] | str:
    """What the overview shows: the dead letters, or why it shows none (the rest of the
    page still loads when Redis does not answer)."""
    if redis is None:
        return "Set ADMIN_REDIS_URL to see them."
    try:
        return await recent(redis)
    except (RedisError, OSError) as exc:
        return f"Could not read them ({type(exc).__name__}): check ADMIN_REDIS_URL."
