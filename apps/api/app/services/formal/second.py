"""A second reading of a question, independent of the first, to settle a disagreement.

The first reader may write the same wrong equations the reply's model did: two readings by
one company's models are no tie-break. The second is a model of a company neither the
reply's nor the first reader's (``formal.readers.tiebreak_reader``), asked by
``chat.formal_tiebreak`` on a contested worked card, in maths and physics. It starts at
finalize and has ``wait`` seconds (``formal_tiebreak_wait_seconds`` at most, and never past
the turn's ``formal_wait_seconds`` from the stream's end): a reading still out then is none.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from app.core.aio import result_in_time
from app.core.config import Settings
from app.services.formal.answer import FormalAnswer

Reader = Callable[..., Coroutine[Any, Any, FormalAnswer | None]]


async def second_answer(
    read: Reader, question: str, settings: Settings, *, model_alias: str, wait: float
) -> FormalAnswer | None:
    """``read``'s answer to ``question`` by ``model_alias``, or None with none in ``wait``."""
    if wait <= 0:
        return None
    task: asyncio.Task[FormalAnswer | None] = asyncio.create_task(
        read(question, settings, model_alias=model_alias)
    )
    return await result_in_time(task, wait)
