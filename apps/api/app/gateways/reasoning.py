"""The OpenRouter ``reasoning`` body for a turn's thinking level.

Each catalog model names one value per level, taken from the efforts OpenRouter
lists for it (GET /api/v1/models): ``thinking_off`` for an ordinary question,
``thinking_on`` for a genuinely hard one, ``thinking_escalate`` when the user
said the answer was wrong. So a level a model does not support is never sent.
"deep" is a question the turn's read calls long or hard (``chat.decision.turn_decision``'s
high effort): the most a turn asks of a model, the escalate value.
"""

from __future__ import annotations

from typing import Any, Literal

from app.models.model_catalog import ChatModel

ThinkingLevel = Literal["off", "hard", "deep", "escalate"]
EFFORTS = frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max"})


def thinking_value(route: ChatModel, thinking: bool | str | None) -> str | None:
    """The model's catalog value for this level. ``True`` is a hard question."""
    if thinking is None:
        return None
    if thinking is False or thinking == "off":
        return route.thinking_off
    if thinking in ("escalate", "deep"):
        return route.thinking_escalate or route.thinking_on
    return route.thinking_on


def reasoning_body(
    route: ChatModel, thinking: bool | str | None, *, budget: int = 0
) -> dict[str, Any] | None:
    """``{"effort": ...}`` or ``{"enabled": false}``; None sends nothing. A ``budget`` caps
    the thinking in tokens instead, on a model that takes one (``reasoning_token_cap``):
    OpenRouter takes an effort or a cap, never both."""
    value = thinking_value(route, thinking)
    if value == "off":
        return {"enabled": False}
    if value in EFFORTS:
        # Every thinking level gets the one cap: Qwen3.8 thought to 8,192 tokens at
        # "minimal" and at "high" alike, so its efforts were never a level.
        if budget > 0 and route.reasoning_token_cap and value != "none":
            return {"max_tokens": budget}
        return {"effort": value}
    return None
