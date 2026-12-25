"""Perplexity's Decider through OpenRouter: closed questions about a text, answered with
probabilities.

Not a chat completion: ``POST /api/alpha/decisions`` takes a ``state`` (the text to judge)
and named questions, each a ``choice`` among described options, a ``noul`` (yes or no, as
the probability of yes) or a ``score`` over described levels, and answers each with its
probabilities. It writes no text. Output is validated before anyone reads it; a failure
raises for the caller to decide (the turn's read leaves the turn to the rules).
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.gateways.http_client import get_pooled_client
from app.gateways.openrouter_privacy import provider_preferences

DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"
# The pooled client's ceiling; each call passes its own, shorter, budget.
_CLIENT_TIMEOUT_SECONDS = 5.0
# A call refused for the rate limit is asked once more after this long. A turn sends up to six
# calls at once and 7 to 18% were refused, each within 0.1 s; a second try answered four in
# five (120 calls, 2026-12-25). One refusal left standing opens the Decider's breaker, and for
# 30 seconds no message of anyone's was asked whether it wants a text to copy or steps.
_AGAIN_SECONDS = 0.05


class DeciderAnswer(BaseModel):
    """One question's answer: a choice with its probabilities, or a yes probability."""

    type: Literal["choice", "noul", "score"]
    choice: str | None = None
    probabilities: dict[str, float] = Field(default_factory=dict)
    confidence: float | None = None
    noul: float | None = None
    score: float | None = None


class DeciderUsage(BaseModel):
    input_tokens: int = 0
    cost: float = 0.0


class DeciderReply(BaseModel):
    answers: dict[str, DeciderAnswer]
    usage: DeciderUsage = Field(default_factory=DeciderUsage)


async def decide(
    settings: Settings,
    *,
    model: str,
    state: str,
    questions: dict[str, dict[str, Any]],
    seconds: float,
) -> DeciderReply:
    """The Decider's answers to ``questions`` about ``state``. Raises on any failure."""
    if not settings.openrouter_api_key:
        raise RuntimeError("no OpenRouter key")
    ask = {
        "model": model,
        "state": state,
        "questions": questions,
        "provider": provider_preferences(),
    }
    async with asyncio.timeout(seconds):
        response = await _post(settings, ask, seconds)
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
            await asyncio.sleep(_AGAIN_SECONDS)
            response = await _post(settings, ask, seconds)
    response.raise_for_status()
    return DeciderReply.model_validate(response.json())


async def _post(settings: Settings, ask: dict[str, Any], seconds: float) -> httpx.Response:
    return await get_pooled_client(_CLIENT_TIMEOUT_SECONDS).post(
        DECISIONS_URL,
        headers={"Authorization": f"Bearer {settings.openrouter_api_key}"},
        json=ask,
        timeout=seconds,
    )
