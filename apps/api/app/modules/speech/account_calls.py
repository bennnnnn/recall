"""Every live call an account has open, hung up: what a deleted account's sweep does first.

Live talk and live dictation each keep their OpenAI call's id under the account
(``live_call``, ``dictation``), and a delayed job hangs each up when its time runs out. A
deleted account's sweep purges both, every Redis key and every job naming the user, and its
sessions are already gone, so the phone cannot end a call either: a call open at the delete
ran on until OpenAI's own limit, on a server that no longer knew it. The sweep runs this
before it purges anything (``account.lifecycle.sweep_deleted_account``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

from redis.asyncio import Redis

from app.core.config import Settings
from app.exceptions import OpenCallsUnconfirmedError
from app.modules.speech import dictation, live_call

_SCAN_COUNT = 500

HangUp = Callable[[Redis, Settings, UUID, str], Awaitable[bool]]


async def hang_up_account_calls(redis: Redis, settings: Settings, user_id: UUID) -> None:
    """Hang up every live talk call and live dictation the account has open.

    Raises ``OpenCallsUnconfirmedError`` while OpenAI does not confirm one, naming the keys
    that find those calls and the jobs that end them: the sweep keeps both and purges the
    rest, and the job retries (each hang-up is idempotent).
    """
    unconfirmed: list[str] = []
    kinds: tuple[tuple[str, HangUp], ...] = (
        (live_call._call_key(user_id, "*"), live_call.end_call),
        (dictation._call_key(user_id, "*"), dictation._hang_up),
    )
    for pattern, hang_up in kinds:
        async for raw in redis.scan_iter(match=pattern, count=_SCAN_COUNT):
            key = raw.decode() if isinstance(raw, bytes | bytearray) else str(raw)
            session_id = key.rsplit(":", 1)[-1]
            if not await hang_up(redis, settings, user_id, session_id):
                unconfirmed.append(key)
    if unconfirmed:
        raise OpenCallsUnconfirmedError(
            tuple(unconfirmed), frozenset({live_call.HANGUP_JOB, dictation.HANGUP_JOB})
        )
