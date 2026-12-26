"""HTTP for maths: the calculator page asks what a draft with letters or calculus comes to."""

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.deps import get_current_user, get_settings_dep
from app.core.log_context import bound_log_ids
from app.core.rate_limit import allow_request_unless_down
from app.core.redis import get_redis_client
from app.core.sympy_executor import WorkerBusyError, run_sympy
from app.exceptions import RateLimitedError
from app.models.orm import User
from app.modules.math.calculator.answer import calculate
from app.modules.math.calculator.worked_out import AnswerKind

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/math", tags=["math"])

# The page asks once a pause, about one a second at the most.
_RATE_LIMIT = 90
_RATE_WINDOW_SECONDS = 60


class CalculateRequest(BaseModel):
    draft: str = Field(min_length=1, max_length=400)


class CalculateResponse(BaseModel):
    """``kind`` is null when the page shows nothing."""

    kind: AnswerKind | None = None
    latex: str = ""


@router.post("/calculate")
async def calculate_draft(
    body: CalculateRequest,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings_dep),
) -> CalculateResponse:
    if not settings.math_tools_enabled:
        return CalculateResponse()
    if not await allow_request_unless_down(
        get_redis_client(),
        f"rate:calculate:{user.id}",
        limit=_RATE_LIMIT,
        window_seconds=_RATE_WINDOW_SECONDS,
    ):
        raise RateLimitedError(
            "Too many requests. Try again shortly.", retry_after_seconds=_RATE_WINDOW_SECONDS
        )
    try:
        # One draft of a user's at a time, on a turn apart from their Send's.
        with bound_log_ids(user_id=f"{user.id}:calculator"):
            answer = await run_sympy(
                calculate, body.draft, timeout=settings.stem_solve_timeout_seconds
            )
    except WorkerBusyError as busy:
        # Never worked, so no answer to keep: the phone asks again when it comes back to it.
        raise RateLimitedError(
            "The calculator is busy. Try again shortly.", retry_after_seconds=1
        ) from busy
    except TimeoutError:
        # A draft is only being typed: Send still asks the chat.
        logger.info("calculator draft ran out of time chars=%d", len(body.draft))
        return CalculateResponse()
    if answer is None:
        return CalculateResponse()
    return CalculateResponse(kind=answer.kind, latex=answer.latex)
