"""Every live call an account has open, hung up: what a deleted account's sweep does first.

Live dictation keeps its OpenAI call's id under the account (``dictation``), and a delayed
job hangs it up when its time runs out. A deleted account's sweep purges both, every Redis
key and every job naming the user, and its sessions are already gone, so the phone cannot end
a call either: a call open at the delete ran on until OpenAI's own limit, on a server that no
longer knew it. The sweep runs this before it purges anything
(``account.lifecycle.sweep_deleted_account``). Live talk's transcriber is kept the same way
(``live_listen``), so this hangs it up too; the rest of live talk runs on the server's own
socket, which a deleted account's sessions close.
"""

from __future__ import annotations

from uuid import UUID

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.redis import redis_text
from app.exceptions import OpenCallsUnconfirmedError
from app.modules.speech import dictation

_SCAN_COUNT = 500


async def hang_up_account_calls(redis: Redis, settings: Settings, user_id: UUID) -> None:
    """Hang up every live dictation the account has open.

    Raises ``OpenCallsUnconfirmedError`` while OpenAI does not confirm one, naming the keys
    that find those calls and the jobs that end them: the sweep keeps both and purges the
    rest, and the job retries (each hang-up is idempotent).
    """
    unconfirmed: list[str] = []
    pattern = dictation._call_key(user_id, "*")
    async for raw in redis.scan_iter(match=pattern, count=_SCAN_COUNT):
        key = redis_text(raw)
        session_id = key.rsplit(":", 1)[-1]
        if not await dictation._hang_up(redis, settings, user_id, session_id):
            unconfirmed.append(key)
    if unconfirmed:
        raise OpenCallsUnconfirmedError(tuple(unconfirmed), frozenset({dictation.HANGUP_JOB}))
