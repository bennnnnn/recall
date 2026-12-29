"""Queue health, the dead-letter queue, and the per-user purge."""

import json
import logging
import re
import time
from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from typing import Any, TypedDict, cast
from uuid import UUID

from redis.asyncio import Redis

from app.core import sentry
from app.core.jobs.delayed import DELAYED_ZSET, delayed_depth, member_fields
from app.core.jobs.queue import (
    JOBS_DLQ_STREAM,
    JOBS_GROUP,
    JOBS_STREAM,
    append_entry,
    hard_maxlen,
    next_stream_id,
)
from app.core.redis import redis_failure_level

logger = logging.getLogger("app.core.jobs")

_DLQ_MAXLEN = 5_000
# A dead letter older than this is trimmed: by then it was replayed or is not coming back.
_DLQ_MAX_AGE_S = 7 * 86_400
# Observe queue health: report backlog, pending entries and the DLQ to Sentry every
# _METRICS_INTERVAL_S, and capture a warning when a count crosses its threshold so a
# backed-up queue or growing DLQ doesn't go unnoticed (the admin DLQ endpoint is
# dev-only, so prod had no signal before).
_METRICS_INTERVAL_S = 300
# Dead letters added since the last report that warrant a warning. The depth itself
# alerted every 5 minutes, from every worker, forever after one provider blip.
_DLQ_GROWTH_ALERT = 20
_DLQ_DEPTH_KEY = "recall:jobs:dlq:reported_depth"
_PENDING_ALERT_THRESHOLD = 50
# Jobs not yet delivered to any worker, and how long the oldest has waited.
_BACKLOG_ALERT_THRESHOLD = 1_000
BACKLOG_AGE_ALERT_S = 600
# One worker reports per interval; the rest skip.
_METRICS_LOCK_KEY = "recall:jobs:metrics:lock"
# Types safe to run again by themselves once their dependency is back: replaying one
# twice does no harm. At most this many per pass, each at most _MAX_AUTO_REPLAYS times.
_AUTO_REPLAY_TYPES = frozenset(
    {"storage_sweep", "account_sweep_backstop", "attachment_index", "transactional_email"}
)
_AUTO_REPLAY_BATCH = 50
# Dead letters read per page while looking for them.
_AUTO_REPLAY_PAGE = 200
_MAX_AUTO_REPLAYS = 3
_AUTO_REPLAY_MIN_AGE_S = 3_600
_AUTO_REPLAY_LOCK_KEY = "recall:jobs:dlq:replay_lock"
_AUTO_REPLAY_INTERVAL_S = 3_600
# Marks a dead letter its handler refused for good (``JobDiscardError``): the auto-replay
# leaves it, a replay by hand still runs it.
_DISCARDED_FIELD = "discarded"


# What a dead letter keeps of its error: a traceback's opening line, its last frames and the
# final exception's line. A chained traceback (SQLAlchemy's around asyncpg's) runs past the
# cap; its end holds the final exception and the frame that raised it
# (``admin_console.dead_letters.error_summary``). A final message too long to keep (a
# ValueError quoting its input, a ValidationError's list) is cut to its first characters, and
# the frames before it are kept from the last back to the cap. Only a last frame whose own
# display (its source line and carets) runs past the room left, about 1.5k characters, is cut
# away with the frames before it.
_ERROR_CHARS = 2000
_ERROR_HEAD_CHARS = 200
_MESSAGE_CHARS = 300
# Where frames were left out. Found after the last frame a letter kept, it says that frame's
# display overflowed and the frame itself was cut: the last one left is a caller's, and
# ``error_summary`` names none.
ERROR_ELIDED = "\n  …\n"
# One frame of a traceback: its file, line and function. The writer cuts by it and the reader
# names the last one by it, so the two never disagree on what a frame is.
FRAME_LINE = re.compile(r'^[ \t]*File "([^"\n]*)", line (\d+), in ([^\n]*)$', re.MULTILINE)


def final_exception_start(error: str, after: int) -> int:
    """Where a traceback's final exception starts: the first line at the margin after
    ``after``, the end of its last frame (the frame's code is indented under it, and a message
    running onto more lines follows it). ``len(error)`` when no line is."""
    position = after
    for line in error[after:].splitlines(keepends=True):
        if line.strip() and not line[0].isspace():
            return position
        position += len(line)
    return len(error)


def _capped(error: str) -> str:
    if len(error) <= _ERROR_CHARS:
        return error
    frames = list(FRAME_LINE.finditer(error))
    if not frames:
        tail = _ERROR_CHARS - _ERROR_HEAD_CHARS - len(ERROR_ELIDED)
        return error[:_ERROR_HEAD_CHARS] + ERROR_ELIDED + error[-tail:]
    start = final_exception_start(error, frames[-1].end())
    message = error[start:]
    if len(message) > _MESSAGE_CHARS:
        message = message[:_MESSAGE_CHARS] + "…"
    body = error[:start]
    room = _ERROR_CHARS - len(message) - _ERROR_HEAD_CHARS - len(ERROR_ELIDED)
    if len(body) > room + _ERROR_HEAD_CHARS:
        body = body[:_ERROR_HEAD_CHARS] + ERROR_ELIDED + body[-room:]
    return body + message


async def _move_to_dlq(
    redis: Redis,
    entry_id: str,
    fields: dict[str, Any],
    error: str,
    *,
    discarded: bool = False,
) -> None:
    """Persist failed jobs for inspection/replay without blocking the worker.

    ``discarded``: the handler refused the job for good (a deleted user's email, a file
    that ran out its parse); the hourly auto-replay never runs it again."""
    try:
        dlq_fields: dict[str, str] = {
            "original_id": entry_id,
            "type": str(fields.get("type", "")),
            "payload": str(fields.get("payload", "{}")),
            "error": _capped(error),
            "failed_at": datetime.now(UTC).isoformat(),
        }
        if discarded:
            dlq_fields[_DISCARDED_FIELD] = "1"
        dedupe_key = fields.get("dedupe_key")
        if dedupe_key:
            dlq_fields["dedupe_key"] = str(dedupe_key)
        if fields.get("replays"):
            dlq_fields["replays"] = str(fields["replays"])
        if fields.get("origin"):
            dlq_fields["origin"] = str(fields["origin"])
        await redis.xadd(
            JOBS_DLQ_STREAM,
            cast(Any, dlq_fields),
            maxlen=_DLQ_MAXLEN,
            approximate=True,
        )
    except Exception as exc:
        logger.log(
            redis_failure_level(exc), "Failed to write job to DLQ id=%s", entry_id, exc_info=True
        )
        sentry.report_exception("dlq_write_failed")


# ── DLQ inspection / replay ──────────────────────────────────────────────────


class QueueMetrics(TypedDict):
    """A count Redis could not read is None, and ``metrics_error`` names why."""

    dlq_depth: int | None
    pending_entries: int | None
    backlog: int | None
    oldest_undelivered_age_s: float | None
    delayed: int | None
    stream_length: int | None
    metrics_error: str | None


def _entry_age_s(entry_id: str, now: float) -> float:
    ms = int(str(entry_id).partition("-")[0] or 0)
    return max(0.0, now - ms / 1000)


async def _first_undelivered(redis: Redis) -> tuple[dict[str, Any] | None, str | None]:
    """The jobs group's info, and the id of the first entry no worker has been given.

    Undelivered entries follow the group's last-delivered id.
    """
    groups = cast(list[dict[str, Any]], await redis.xinfo_groups(JOBS_STREAM))
    group = next((g for g in groups if g.get("name") == JOBS_GROUP), None)
    last = str(group.get("last-delivered-id") or "0-0") if group else "0-0"
    first = cast(
        list[tuple[str, dict[str, Any]]],
        await redis.xrange(JOBS_STREAM, min=f"({last}" if last != "0-0" else "-", max="+", count=1),
    )
    return group, first[0][0] if first else None


async def _backlog(redis: Redis, now: float) -> tuple[int, float | None]:
    """Entries no worker has been given yet, and the age of the oldest.

    The pending count could not see a backlog: a worker holds at most its running and
    waiting entries.
    """
    group, first_id = await _first_undelivered(redis)
    if first_id is None:
        return 0, None
    lag = group.get("lag") if group else None
    if not isinstance(lag, int):
        # Redis below 7 has no lag field: count from the first undelivered id.
        lag = len(cast(list[Any], await redis.xrange(JOBS_STREAM, min=first_id, max="+")))
    return lag, _entry_age_s(first_id, now)


async def oldest_undelivered_age_s(redis: Redis, now: float) -> float | None:
    """How long the oldest job no worker has been given has waited; None when none waits.

    Three reads at most whatever the backlog: the count ``_backlog`` may scan is not needed here.
    No stream (a Redis flushed or never enqueued to) holds no job.
    """
    if not await redis.exists(JOBS_STREAM):
        return None
    _group, first_id = await _first_undelivered(redis)
    return _entry_age_s(first_id, now) if first_id is not None else None


async def collect_queue_metrics(redis: Redis) -> QueueMetrics:
    """Return the DLQ depth, pending entries, backlog and waiting retries.

    Never raises into the worker loop, but an unreadable count is None, not 0:
    a failing Redis must not read as an empty, healthy queue.
    """
    metrics = QueueMetrics(
        dlq_depth=None,
        pending_entries=None,
        backlog=None,
        oldest_undelivered_age_s=None,
        delayed=None,
        stream_length=None,
        metrics_error=None,
    )
    try:
        metrics["dlq_depth"] = int(await redis.xlen(JOBS_DLQ_STREAM))
        # redis-py parses the XPENDING summary into {"pending": n, "min", "max", "consumers"}.
        summary = cast(dict[str, Any], await redis.xpending(JOBS_STREAM, JOBS_GROUP))
        metrics["pending_entries"] = int(summary["pending"])
        metrics["stream_length"] = int(await redis.xlen(JOBS_STREAM))
        metrics["backlog"], metrics["oldest_undelivered_age_s"] = await _backlog(redis, time.time())
        metrics["delayed"] = await delayed_depth(redis)
    except Exception as exc:
        metrics["metrics_error"] = type(exc).__name__
        logger.warning("jobs queue metrics unreadable: %s", metrics["metrics_error"])
    return metrics


async def _dlq_growth(redis: Redis, depth: int) -> int:
    """Dead letters added since the last report (0 on the first one)."""
    previous = await redis.getset(_DLQ_DEPTH_KEY, str(depth))
    await redis.expire(_DLQ_DEPTH_KEY, _METRICS_INTERVAL_S * 4)
    try:
        return max(0, depth - int(previous)) if previous is not None else 0
    except (TypeError, ValueError):
        return 0


def _alerts(metrics: QueueMetrics, dlq_growth: int) -> list[str]:
    error = metrics["metrics_error"]
    alerts = [f"Jobs queue metrics unreadable ({error})"] if error else []
    if dlq_growth >= _DLQ_GROWTH_ALERT:
        alerts.append(f"Jobs DLQ grew by {dlq_growth} in {_METRICS_INTERVAL_S}s")
    pending, backlog = metrics["pending_entries"], metrics["backlog"]
    if pending is not None and pending >= _PENDING_ALERT_THRESHOLD:
        alerts.append(f"Jobs pending entries {pending} >= {_PENDING_ALERT_THRESHOLD}")
    if backlog is not None and backlog >= _BACKLOG_ALERT_THRESHOLD:
        alerts.append(f"Jobs backlog {backlog} >= {_BACKLOG_ALERT_THRESHOLD}")
    age = metrics["oldest_undelivered_age_s"]
    if age is not None and age >= BACKLOG_AGE_ALERT_S:
        alerts.append(f"Oldest undelivered job waited {int(age)}s >= {BACKLOG_AGE_ALERT_S}s")
    cap, length = hard_maxlen(), metrics["stream_length"]
    if cap is not None and length is not None and length >= cap * 0.9:
        alerts.append(f"Jobs stream at {length} of its {cap} cap: the oldest jobs are dropped next")
    return alerts


async def report_queue_metrics(redis: Redis) -> QueueMetrics | None:
    """Report queue metrics to Sentry when it is installed: a breadcrumb every call, and a
    warning when a count crosses its threshold or could not be read at all.

    One worker reports per interval (a lock); the rest read nothing and return None (they
    ran every count's five Redis calls only to drop them). The DLQ alerts on growth, not
    depth. Old dead letters are trimmed by age here.
    """
    try:
        if not await redis.set(_METRICS_LOCK_KEY, "1", ex=_METRICS_INTERVAL_S - 5, nx=True):
            return None
    except Exception as exc:
        logger.log(
            redis_failure_level(exc),
            "jobs metrics lock unavailable; reporting anyway",
            exc_info=True,
        )
    metrics = await collect_queue_metrics(redis)
    growth = 0
    if metrics["dlq_depth"] is not None:
        try:
            growth = await _dlq_growth(redis, metrics["dlq_depth"])
            await _trim_old_dead_letters(redis)
        except Exception as exc:
            logger.log(redis_failure_level(exc), "DLQ growth read failed", exc_info=True)
    sentry.report_breadcrumb(
        "jobs.queue",
        f"queue metrics: dlq={metrics['dlq_depth']} pending={metrics['pending_entries']} "
        f"backlog={metrics['backlog']}",
        level="info",
        data=metrics,
    )
    for alert in _alerts(metrics, growth):
        sentry.report_message(alert, level="warning")
    return metrics


async def _trim_old_dead_letters(redis: Redis) -> None:
    oldest_kept_ms = int((time.time() - _DLQ_MAX_AGE_S) * 1000)
    # Exact: the DLQ is small, and an approximate trim may keep a whole old node.
    await redis.xtrim(JOBS_DLQ_STREAM, minid=f"{oldest_kept_ms}-0", approximate=False)


async def list_dlq(redis: Redis, *, count: int = 50) -> list[dict[str, Any]]:
    """Return up to `count` recent DLQ entries for inspection."""
    resp = await redis.xrevrange(JOBS_DLQ_STREAM, count=count)
    out: list[dict[str, Any]] = []
    if not resp:
        return out
    for entry in resp:
        entry_id, fields = entry
        f = cast(dict[str, Any], fields)
        out.append(
            {
                "id": entry_id,
                "original_id": f.get("original_id", ""),
                "type": f.get("type", ""),
                "payload": f.get("payload", "{}"),
                "error": f.get("error", ""),
                "failed_at": f.get("failed_at", ""),
                "dedupe_key": f.get("dedupe_key", ""),
                "replays": f.get("replays", ""),
                "origin": f.get("origin", ""),
                # "1" when its handler refused it for good: the hourly replay leaves it.
                "discarded": f.get(_DISCARDED_FIELD, ""),
            }
        )
    return out


# ── account delete ───────────────────────────────────────────────────────────

_PURGE_SCAN_BATCH = 500


def _payload_user_id(fields: dict[str, Any]) -> str | None:
    try:
        payload = json.loads(fields.get("payload") or "{}")
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    raw = payload.get("user_id")
    return str(raw) if raw else None


async def purge_user_jobs(
    redis: Redis,
    user_id: UUID | str,
    *,
    keep_types: Collection[str] = (),
    batch: int = _PURGE_SCAN_BATCH,
) -> int:
    """Remove every waiting, jobs-stream and DLQ entry whose payload names *user_id*.

    Acked entries stay in the jobs stream until the worker's trim passes them
    (``queue.trim_jobs_stream``, on its reclaim cadence) and dead letters stay a week
    (``_DLQ_MAX_AGE_S``), and their payloads carry chat text; a job waiting for its retry
    (``delayed``) carries the same text and would run again after the delete,
    then fail into the DLQ. Walks each stream in bounded
    XRANGE pages and deletes only entries whose payload ``user_id`` equals
    this one; *keep_types* entries stay (the caller's own running job).
    Worker-only (account delete's sweep): never call it on a request path.
    """
    needle = str(user_id)
    page = max(1, batch)
    removed = await _purge_delayed(redis, needle, keep_types, page)
    for stream in (JOBS_STREAM, JOBS_DLQ_STREAM):
        start = "-"
        while True:
            entries = cast(
                list[tuple[str, dict[str, Any]]],
                await redis.xrange(stream, min=start, max="+", count=page),
            )
            if not entries:
                break
            doomed = [
                entry_id
                for entry_id, fields in entries
                if fields.get("type") not in keep_types and _payload_user_id(fields) == needle
            ]
            if doomed:
                removed += int(await redis.xdel(stream, *doomed) or 0)
            if len(entries) < page:
                break
            start = next_stream_id(entries[-1][0])
    if removed:
        logger.info("Jobs purge user_id=%s removed=%s", needle, removed)
    return removed


async def _purge_delayed(redis: Redis, needle: str, keep_types: Collection[str], page: int) -> int:
    """ZREM the user's waiting entries; a member's payload is a stream entry's fields."""
    doomed: list[str | bytes] = []
    async for member, _score in redis.zscan_iter(DELAYED_ZSET, count=page):
        fields = member_fields(member)
        if fields is None or fields.get("type") in keep_types:
            continue
        if _payload_user_id(fields) == needle:
            doomed.append(member)
    removed = 0
    for start in range(0, len(doomed), page):
        removed += int(await redis.zrem(DELAYED_ZSET, *doomed[start : start + page]) or 0)
    return removed


async def replay_dlq(redis: Redis, *, count: int = 50, delete: bool = True) -> int:
    """Re-enqueue up to `count` DLQ entries back onto the jobs stream.

    Returns the number of entries replayed. When ``delete`` is True (default),
    replayed entries are trimmed from the DLQ so they aren't replayed twice.
    """
    entries = await list_dlq(redis, count=count)
    replayed = 0
    for entry in entries:
        job_type = entry.get("type") or ""
        if not job_type:
            continue
        try:
            fields: dict[str, str] = {
                "type": job_type,
                "payload": str(entry.get("payload", "{}")),
            }
            dedupe_key = entry.get("dedupe_key") or ""
            if dedupe_key:
                fields["dedupe_key"] = str(dedupe_key)
            if entry.get("origin"):
                fields["origin"] = str(entry["origin"])
            # Same hard ceiling as enqueue: the soft cap here would trim
            # queued and pending work whenever a backlog exists.
            await append_entry(redis, fields)
            if delete:
                await redis.xdel(JOBS_DLQ_STREAM, entry["id"])
            replayed += 1
        except Exception:
            logger.exception("Failed to replay DLQ entry id=%s", entry.get("id"))
    return replayed


async def replay_safe_dlq_entries(
    redis: Redis, *, now: float | None = None, page_size: int = _AUTO_REPLAY_PAGE
) -> int:
    """Re-enqueue dead letters of types safe to run again, at most hourly and boundedly.

    Documents uploaded, emails sent and storage swept during an outage stayed lost unless
    someone replayed the DLQ by hand. Each entry is replayed at most ``_MAX_AUTO_REPLAYS``
    times and only after it has sat an hour, so a dependency that stays down cannot loop.
    """
    try:
        if not await redis.set(_AUTO_REPLAY_LOCK_KEY, "1", ex=_AUTO_REPLAY_INTERVAL_S, nx=True):
            return 0
    except Exception as exc:
        logger.log(redis_failure_level(exc), "DLQ auto-replay lock unavailable", exc_info=True)
        return 0
    cutoff_ms = int(((now if now is not None else time.time()) - _AUTO_REPLAY_MIN_AGE_S) * 1000)
    replayed = 0
    # Oldest first, a page at a time, and only entries past the hour: it read the whole
    # DLQ (up to 5,000 entries) to replay at most 50.
    start = "-"
    while replayed < _AUTO_REPLAY_BATCH:
        page = cast(
            list[tuple[str, dict[str, Any]]],
            await redis.xrange(JOBS_DLQ_STREAM, min=start, max=str(cutoff_ms), count=page_size),
        )
        for entry_id, fields in page:
            if replayed >= _AUTO_REPLAY_BATCH:
                break
            if await _auto_replay(redis, entry_id, fields):
                replayed += 1
        if len(page) < page_size:
            break
        start = next_stream_id(page[-1][0])
    if replayed:
        logger.info("DLQ auto-replay re-enqueued count=%s", replayed)
    return replayed


def replays_by_itself(entry: Mapping[str, Any]) -> bool:
    """Whether the hourly pass will replay this dead letter: its type is safe to run again,
    it has replays left and its handler did not refuse it for good. Otherwise only a replay
    by hand (``scripts/replay_dlq.py``) runs it again."""
    if entry.get("type") not in _AUTO_REPLAY_TYPES or entry.get(_DISCARDED_FIELD):
        return False
    return _replays_of(entry) < _MAX_AUTO_REPLAYS


def _replays_of(entry: Mapping[str, Any]) -> int:
    try:
        return int(entry.get("replays") or 0)
    except (TypeError, ValueError):
        return 0


async def _auto_replay(redis: Redis, entry_id: str, entry: dict[str, Any]) -> bool:
    """Re-enqueue one dead letter the hourly pass replays (``replays_by_itself``); whether
    it went back."""
    if not replays_by_itself(entry):
        return False
    replays = _replays_of(entry)
    fields: dict[str, str] = {
        "type": str(entry["type"]),
        "payload": str(entry.get("payload", "{}")),
        "replays": str(replays + 1),
    }
    if entry.get("dedupe_key"):
        fields["dedupe_key"] = str(entry["dedupe_key"])
    if entry.get("origin"):
        fields["origin"] = str(entry["origin"])
    try:
        await append_entry(redis, fields)
        await redis.xdel(JOBS_DLQ_STREAM, entry_id)
    except Exception:
        logger.warning("DLQ auto-replay failed id=%s", entry_id, exc_info=True)
        return False
    return True
