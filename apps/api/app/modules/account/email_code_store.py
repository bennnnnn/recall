"""Where an address's sign-in codes are kept, each with its own account, tries and expiry.

* ``code_key``: the last code whose email went out, a hash (digest, user, tries).
* ``staged_key``: the code whose email is going out now, kept beside it until the send ends.
* ``uncertain_key``: every code whose send lost its answer, one field each (its digest) with
  its account, tries and deadline: such an email may still arrive, and a lost answer gives
  its minute back, so several can be out at once; a newer one never replaces an older
  (review of #3199). A confirmed send ends them all.

A try (``try_code``) reads all three at once and uses them all up together.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import time
from collections.abc import Mapping
from typing import Any, NamedTuple
from uuid import UUID

from redis import exceptions as redis_exc
from redis.asyncio import Redis
from redis.asyncio.client import Pipeline
from redis.typing import EncodableT, FieldT

from app.core.config import Settings
from app.core.redis_watch import watched
from app.exceptions import RedisUnavailableError

logger = logging.getLogger(__name__)

CODE_TTL_SECONDS = 10 * 60


def _hmac(settings: Settings, text: str) -> str:
    return hmac.new(settings.jwt_secret.encode(), text.encode(), hashlib.sha256).hexdigest()


def code_key(settings: Settings, address: str) -> str:
    """The code's hash (digest, account, tries): an HMAC of the address, never the address."""
    return f"auth:email_code:{_hmac(settings, f'email-code-key:{address}')[:32]}"


def code_digest(settings: Settings, address: str, code: str) -> str:
    """Bound to the address: a code sent to one address checks for no other."""
    return _hmac(settings, f"email-code:{address}:{code}")


def as_text(value: object) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


def staged_key(key: str) -> str:
    return key + ":next"


def uncertain_key(key: str) -> str:
    """Every code whose send lost its answer, a field each (``_Uncertain``)."""
    return key + ":uncertain"


async def stage(
    redis: Redis, settings: Settings, address: str, code: str, user_id: UUID | None
) -> None:
    """Store the replacement before sending, without extending the previous code."""
    base = code_key(settings, address)
    key, uncertain = staged_key(base), uncertain_key(base)
    fields: dict[FieldT, EncodableT] = {
        "digest": code_digest(settings, address, code),
        "user": "" if user_id is None else str(user_id),
        "tries": 0,
    }

    async def replace(pipe: Pipeline) -> None:
        # A delivered code can still be staged if finalizing it lost Redis.
        # Preserve its remaining lifetime and attempts until delivery is confirmed.
        await pipe.watch(key, uncertain)
        old = _fields(await pipe.hgetall(key))
        held = None
        if old:
            held = _live_uncertain(await pipe.hgetall(uncertain))
            remaining = await pipe.pttl(key)
            if remaining > 0:
                held[old["digest"]] = _Uncertain(
                    old["user"], int(old["tries"]), time.time() + remaining / 1000
                )
        pipe.multi()
        if held is not None:
            _write_uncertain(pipe, uncertain, held)
        pipe.hset(key, mapping=fields)
        pipe.expire(key, CODE_TTL_SECONDS)
        await pipe.execute()

    try:
        await watched(redis, replace)
    except redis_exc.RedisError as exc:
        raise RedisUnavailableError("email code store unavailable") from exc


async def finish(
    redis: Redis,
    settings: Settings,
    address: str,
    code: str,
    user_id: UUID | None,
    *,
    sent: bool | None,
) -> None:
    """End this send's staging: a sent code replaces the last (and ends every uncertain one),
    an unsent one goes, and one whose send lost its answer (``sent`` None) joins the
    uncertain codes with the life it had left. Only this send's own staged code, never one a
    try used up or a later start staged; a store failure here leaves it to expire."""
    key = code_key(settings, address)
    staged = staged_key(key)
    uncertain = uncertain_key(key)
    digest = code_digest(settings, address, code)
    owner = "" if user_id is None else str(user_id)

    async def end(pipe: Pipeline) -> None:
        await pipe.watch(staged, uncertain)
        stored = _fields(await pipe.hgetall(staged))
        if stored.get("digest") != digest or stored.get("user") != owner:
            return
        held = None
        if sent is None:
            held = _live_uncertain(await pipe.hgetall(uncertain))
            left = await pipe.ttl(staged)
            held[digest] = _Uncertain(owner, int(stored["tries"]), time.time() + max(left, 0))
        pipe.multi()
        if held is not None:
            pipe.delete(staged)
            _write_uncertain(pipe, uncertain, held)
        elif sent:
            pipe.rename(staged, key)
            pipe.expire(key, CODE_TTL_SECONDS)
            pipe.delete(uncertain)
        else:
            pipe.delete(staged)
        await pipe.execute()

    try:
        await watched(redis, end)
    except redis_exc.RedisError:
        logger.warning("Could not finalize a sign-in code. Its staged copy expires automatically.")


class NoCode(Exception):
    """No code is kept for the address: none sent, or it expired or was used up."""


class WrongCode(Exception):
    """The code is none of the address's; ``ended`` when that try used up their tries."""

    def __init__(self, *, ended: bool) -> None:
        super().__init__("wrong code")
        self.ended = ended


async def try_code(redis: Redis, key: str, digest: str, max_tries: int) -> str:
    """One try at ``digest`` against every code ``key`` holds, as one transaction: the
    matching code's own account ("" for an address with none), all of them used up. A wrong
    try counts against each; the one that brings any to ``max_tries`` ends them all. Raises
    ``NoCode``, ``WrongCode``, or ``WatchContendedError`` when every round lost to other
    writes (a flood at one address)."""
    staged = staged_key(key)
    uncertain = uncertain_key(key)

    async def attempt(pipe: Pipeline) -> str:
        await pipe.watch(key, staged, uncertain)
        kept = {name: _fields(await pipe.hgetall(name)) for name in (key, staged)}
        kept = {name: row for name, row in kept.items() if "digest" in row}
        held = _live_uncertain(await pipe.hgetall(uncertain))
        if not kept and not held:
            raise NoCode
        owners = {row["digest"]: row["user"] for row in kept.values()}
        owners.update({held_digest: entry.user for held_digest, entry in held.items()})
        owner = next((user for d, user in owners.items() if hmac.compare_digest(d, digest)), None)
        tries = [int(row["tries"]) for row in kept.values()] + [e.tries for e in held.values()]
        ended = any(count + 1 >= max_tries for count in tries)
        pipe.multi()
        if owner is not None or ended:
            pipe.delete(key, staged, uncertain)
        else:
            for name in kept:
                pipe.hincrby(name, "tries", 1)
            if held:
                counted = {d: entry._replace(tries=entry.tries + 1) for d, entry in held.items()}
                _write_uncertain(pipe, uncertain, counted)
        await pipe.execute()
        if owner is None:
            raise WrongCode(ended=ended)
        return owner

    return await watched(redis, attempt)


class _Uncertain(NamedTuple):
    user: str
    tries: int
    until: float


def _fields(raw: Mapping[Any, Any]) -> dict[str, str]:
    return {as_text(k): as_text(v) for k, v in raw.items()}


def _live_uncertain(raw: Mapping[Any, Any]) -> dict[str, _Uncertain]:
    """The uncertain codes still within their deadline, by digest."""
    now = time.time()
    held = {}
    for digest, value in _fields(raw).items():
        try:
            entry = _Uncertain(*json.loads(value))
        except (TypeError, ValueError):
            continue
        if entry.until > now:
            held[digest] = entry
    return held


def _write_uncertain(pipe: Pipeline, uncertain: str, held: dict[str, _Uncertain]) -> None:
    """Replace the uncertain codes with ``held``, the hash living as long as the latest."""
    pipe.delete(uncertain)
    if not held:
        return
    pipe.hset(uncertain, mapping={d: json.dumps(list(entry)) for d, entry in held.items()})
    pipe.expire(uncertain, max(1, math.ceil(max(e.until for e in held.values()) - time.time())))
