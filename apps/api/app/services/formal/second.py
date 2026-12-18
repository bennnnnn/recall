"""A second reading of a question, independent of the first, to settle a disagreement.

The first reader (``ROUTING.physics_setup``) may write the same wrong equations the reply's
model did: two readings by one model are no tie-break. The second is another company's
model (``ROUTING.physics_setup_second``), the reader ``physics.cross_check`` asks on a doubt
and ``chat.formal_tiebreak`` asks on a contested worked card, in maths and physics. It starts
at finalize and has ``formal_wait_seconds`` from then (the first ran beside the whole
streamed reply): a reading still out then is none.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from app.core.aio import result_in_time
from app.core.config import Settings
from app.services.formal.answer import FormalAnswer

Reader = Callable[..., Coroutine[Any, Any, FormalAnswer | None]]


async def second_answer(read: Reader, question: str, settings: Settings) -> FormalAnswer | None:
    """``read``'s answer to ``question`` by the second reader, or None with none in time."""
    from app.models.routing_lanes import ROUTING

    task: asyncio.Task[FormalAnswer | None] = asyncio.create_task(
        read(question, settings, model_alias=ROUTING.physics_setup_second)
    )
    return await result_in_time(task, settings.formal_wait_seconds)
