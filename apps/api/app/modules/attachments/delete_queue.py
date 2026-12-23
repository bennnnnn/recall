"""The queue of failed storage deletes, which the orphan reaper retries (``lifecycle``).

Its own module, below the modules that delete: thumbnails queue a failed take-back here, and
lifecycle, which deletes thumbnails, retries the queue.
"""

from __future__ import annotations

import logging
import time

from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

# Failed R2 deletes, retried by the orphan reaper: member = storage key, score = when the
# next attempt is due. A plain set had no bound and was read whole every cycle.
PENDING_STORAGE_DELETE_KEY = "recall:storage:pending_delete:due"
_PENDING_MAX = 50_000


async def enqueue_failed_storage_deletes(keys: list[str]) -> None:
    """Keep failed R2 deletes so the orphan reaper can retry after rows are gone."""
    if not keys:
        return
    try:
        redis = get_redis_client()
        # Supersede even an in-flight retry's future lease. Its acknowledgement
        # must not erase a corrective delete requested after it started.
        await redis.zadd(PENDING_STORAGE_DELETE_KEY, dict.fromkeys(keys, time.time()))
        size = int(await redis.zcard(PENDING_STORAGE_DELETE_KEY))
        if size > _PENDING_MAX:
            # Past the cap the latest-due keys go: those objects stay in R2 until a sweep.
            await redis.zremrangebyrank(PENDING_STORAGE_DELETE_KEY, _PENDING_MAX, -1)
            logger.error("Pending storage deletes over %s; dropped the latest-due", _PENDING_MAX)
    except Exception:
        logger.warning("Could not enqueue failed storage deletes", exc_info=True)
