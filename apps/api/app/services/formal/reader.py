"""One model's reading of a question written down as maths, and the server's solve of it.

A subject brings its own prompt (physics' setup, maths' word problem); the read, its spend
gate, its structured call and the solve in the SymPy pool are this one module's
(``physics.formal_read``, ``math.formal_read``).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.services.formal.problem import FormalProblem

logger = logging.getLogger(__name__)

_MAX_CHARS = 2000


async def read_setup(
    settings: Settings,
    question: str,
    prompt: str,
    *,
    model_alias: str,
    max_tokens: int,
    usage: dict[str, int] | None = None,
    label: str = "formal",
) -> FormalProblem | None:
    """The model's setup of ``question`` under ``prompt``, or None when there is no read
    (the spend cap, a failure, a timeout: a read is a hint). Only ``model_alias`` reads: a
    reading is named by its reader's company (``chat.formal_turn``), so a backup model that
    stood in for a refusal would be a reading of a company nobody chose, maybe the reply's
    own (review of #3129)."""
    from app.core.redis import get_redis_client
    from app.gateways.structured_completion import complete_structured
    from app.services import quota as quota_service

    try:
        if await quota_service.global_spend_exceeded(get_redis_client(), settings):
            return None
        return await complete_structured(
            settings=settings,
            model_alias=model_alias,
            messages=[
                {"role": "system", "content": prompt},
                {"role": "user", "content": question[:_MAX_CHARS]},
            ],
            schema=FormalProblem,
            max_tokens=max_tokens,
            usage=usage,
            timeout_seconds=settings.formal_read_timeout_seconds,
            allow_fallback=False,
            refusal_fallback=False,
            quiet_timeout=True,
        )
    except Exception as exc:  # A read is a hint: any failure reads nothing.
        logger.info("%s setup read failed (%s)", label, type(exc).__name__)
        return None


@dataclass(frozen=True)
class FormalReading:
    """The model's setup of a question and the server's solve of it (``FormalResult`` JSON,
    solved or refused), both kept: the second reading a verified answer is held to
    (``physics.cross_check``) as well as the answer a reply is held to (``formal_answer``)."""

    setup: FormalProblem
    result: dict[str, Any]


async def solved_reading(
    setup: FormalProblem, question: str, settings: Settings, *, label: str = "formal"
) -> FormalReading:
    """``setup`` solved by the server in the SymPy pool; a pool that fails solves nothing."""
    from app.core.sympy_executor import run_sympy
    from app.services.formal.solve import solve_formal

    try:
        raw = await run_sympy(
            solve_formal,
            setup.model_dump_json(),
            question,
            timeout=settings.stem_solve_timeout_seconds,
        )
    except Exception as exc:  # the pool timed out or failed: the setup alone is the reading
        logger.info("%s setup not solved (%s)", label, type(exc).__name__)
        return FormalReading(setup, {"solved": False, "reason": "not solved"})
    return FormalReading(setup, json.loads(raw))
