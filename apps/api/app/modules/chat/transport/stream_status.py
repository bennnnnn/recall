"""Stream status phases emitted to clients while a turn works on its reply."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Literal, Protocol, TypeGuard, get_args

from app.core.loop_budget import within_budget
from app.services.solving import SubjectName

StreamStatusPhase = Literal[
    "preparing",
    "remembering",
    "reading_files",
    "searching",
    "calculating",
    "physics",
    "chemistry",
    # The model is reasoning (its reasoning streams, or text is held as reasoning).
    "thinking",
    "composing",
    # Tool-loop activity: AI image generation, and a real reference-photo lookup.
    "image_gen",
    "finding_photo",
    # The tool-selection round: which tools, if any, the reply needs.
    "planning",
    # The streamed reply's answer is being checked before it saves.
    "checking",
    # The reply has streamed; the real photo above it is still being found.
    "answer_photo",
    # The step after the reply's text has ended: no label while the reply saves.
    "finishing",
    # Not a label: the text streamed so far is taken back (a reply that said it couldn't
    # check live facts, ``tool_loop.live_denial``), a new answer follows and done carries it.
    "retract",
]

# Every phase, each with a label on the phone.
STREAM_STATUS_PHASES: frozenset[str] = frozenset(get_args(StreamStatusPhase))

# Status detail is rendered inline in the client label ("Searching — “…”"),
# so keep it short on the wire.
STATUS_DETAIL_MAX_CHARS = 80

# A step that waits this long is worth a label; a quicker one never flashes one.
SLOW_STEP_SECONDS = 1.0


def status_phase_for_subject(
    subject: SubjectName,
) -> StreamStatusPhase:
    """Bubble phase for one subject, as its adapter names it (maths keeps the calculating
    label). A phase the phone has no label for shows the calculating one."""
    from app.services.subjects.registry import subject_adapter

    phase = subject_adapter(subject).status_phase
    return phase if _is_phase(phase) else "calculating"


def _is_phase(phase: str) -> TypeGuard[StreamStatusPhase]:
    return phase in STREAM_STATUS_PHASES


class StreamStatusFn(Protocol):
    """Status emitter; `detail` optionally carries turn context (e.g. the
    web-search query) so clients can render an activity-specific label, and
    `elapsed_ms` how long the phase had already run when it was sent, so a
    client can count on from it. `no_emoji` (on ``composing``) says the reply takes no
    emoji at any setting, so the client's draft drops them as the saved reply will
    (``emoji_placement.reply_takes_no_emoji``)."""

    def __call__(
        self,
        phase: str,
        detail: str | None = None,
        *,
        elapsed_ms: int | None = None,
        no_emoji: bool = False,
    ) -> Awaitable[None]: ...


# One chunk of a reasoning model's thinking text, as it streams.
StreamReasoningFn = Callable[[str], Awaitable[None]]


def clip_status_detail(detail: str | None) -> str | None:
    """Normalize whitespace and bound the detail string for the wire."""
    if not detail:
        return None
    flattened = " ".join(detail.split()).strip()
    if not flattened:
        return None
    if len(flattened) > STATUS_DETAIL_MAX_CHARS:
        return flattened[: STATUS_DETAIL_MAX_CHARS - 1].rstrip() + "…"
    return flattened


def thinking_status(
    on_status: StreamStatusFn | None, asked_at: float
) -> Callable[[], Awaitable[None]] | None:
    """The model stream's thinking signal as one ``thinking`` status per turn.

    It carries how long the model has been working on the reply (since
    ``asked_at``, a ``time.perf_counter`` reading), so the client's count starts
    from the request, not from when the status reached it. A backup model that
    thinks too sends nothing more: the client's count runs on.
    """
    if on_status is None:
        return None
    sent = False

    async def emit() -> None:
        nonlocal sent
        if sent:
            return
        sent = True
        await on_status("thinking", elapsed_ms=int((time.perf_counter() - asked_at) * 1000))

    return emit


async def announced_if_slow[T](
    work: Awaitable[T],
    on_status: StreamStatusFn | None,
    phase: StreamStatusPhase,
    *,
    after_seconds: float | None = None,
    then: StreamStatusPhase | None = None,
    found: Callable[[T], bool] | None = None,
) -> T:
    """Await ``work``, sending ``phase`` only once it has run ``after_seconds``
    (``SLOW_STEP_SECONDS`` by default), and ``then`` once it ends, when ``phase``
    went out: a label must not outlive its step. A quick step whose result ``found`` calls
    something still sends ``phase`` as it ends: the phone warms what that phase draws
    (``useWarmRenderers``' figure phases) and the turn's analytics name its tool."""
    if on_status is None:
        return await work
    # Its own task: held to the budget of the finalize pass that started it, when one did.
    task = asyncio.ensure_future(within_budget(work))
    announced = False
    try:
        wait = SLOW_STEP_SECONDS if after_seconds is None else after_seconds
        done, _pending = await asyncio.wait({task}, timeout=wait)
        if not done:
            await on_status(phase)
            announced = True
        result = await task
        if not announced and found is not None and found(result):
            await on_status(phase)
        return result
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        if announced and then is not None:
            await on_status(then)
