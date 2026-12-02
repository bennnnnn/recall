"""Redis must never evict a key: boot checks the policy where the server says it.

Redis holds what may not quietly vanish: revoked sessions (``revoked:jti:``,
``revoked:sid:``), quota and spend counters, per-chat locks and the job stream. An
evicting policy drops keys under memory pressure, and the keys with a TTL go first
under the ``volatile-*`` policies, revocations among them: a signed-out session
would work again. ``noeviction`` makes a full Redis refuse writes instead, which
every caller already treats as Redis being down (fail closed).

A managed Redis may refuse ``CONFIG GET`` (Upstash keeps eviction as a switch in its
console, which must stay off: docs/PRODUCTION.md §2); its ``INFO memory`` still says
the policy, so boot reads that next. Where neither says it, boot logs so and goes on,
as it does when Redis is down.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings

logger = logging.getLogger(__name__)

SAFE_POLICY = "noeviction"
_READ_TIMEOUT_SECONDS = 3.0


async def read_eviction_policy(redis: Redis) -> str | None:
    """The server's ``maxmemory-policy``, or None where it cannot be read."""
    policy = await _read(redis.config_get("maxmemory-policy"), "maxmemory-policy")
    if policy is None:
        policy = await _read(redis.info("memory"), "maxmemory_policy")
    if policy is None:
        logger.info(
            "Redis eviction policy not readable; keep eviction off in the "
            "provider's console (docs/PRODUCTION.md §2)"
        )
    return policy


async def _read(call: Awaitable[object], field: str) -> str | None:
    """One field of a CONFIG GET or INFO reply; None when refused, late or absent."""
    try:
        reply = await asyncio.wait_for(call, timeout=_READ_TIMEOUT_SECONDS)
    except (RedisError, OSError, TimeoutError):
        return None
    policy = reply.get(field) if isinstance(reply, dict) else None
    if isinstance(policy, bytes):
        policy = policy.decode()
    return policy.strip().lower() if isinstance(policy, str) and policy.strip() else None


async def check_eviction_policy(redis: Redis, settings: Settings) -> None:
    """Refuse a production boot on an evicting Redis; warn about one anywhere else."""
    policy = await read_eviction_policy(redis)
    if policy is None or policy == SAFE_POLICY:
        return
    message = (
        f"Redis maxmemory-policy is {policy!r}: it evicts keys (signed-out sessions, "
        f"quota counters, locks, queued jobs) under memory pressure. Set it to "
        f"{SAFE_POLICY!r} (docs/PRODUCTION.md §2)."
    )
    if settings.environment == "production":
        raise RuntimeError(message)
    logger.warning(message)
