"""The OpenRouter ``reasoning`` body for a turn's thinking level.

Each catalog model names one value per level, taken from the efforts OpenRouter
lists for it (GET /api/v1/models): ``thinking_off`` for a turn that must not think
(live talk, a reply cut off, a long worksheet), ``thinking_light`` for an ordinary question,
``thinking_on`` for a genuinely hard one, ``thinking_escalate`` when the user
said the answer was wrong. So a level a model does not support is never sent.
"deep" is a question the turn's read calls long or hard (``chat.decision.turn_decision``'s
high effort): the most a turn asks of a model, the escalate value.
"""

from __future__ import annotations

from typing import Any, Literal

from app.models.model_catalog import ChatModel

ThinkingLevel = Literal["off", "light", "hard", "deep", "escalate"]
EFFORTS = frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max"})
# The catalog values that mean the model does not think.
NO_THOUGHT = frozenset({"off", "none"})


def thinking_value(route: ChatModel, thinking: bool | str | None) -> str | None:
    """The model's catalog value for this level. ``True`` is a hard question."""
    if thinking is None:
        return None
    if thinking is False or thinking == "off":
        return route.thinking_off
    if thinking == "light":
        return route.thinking_light or route.thinking_off
    if thinking in ("escalate", "deep"):
        return route.thinking_escalate or route.thinking_on
    return route.thinking_on


def thinks(route: ChatModel, thinking: bool | str | None) -> bool:
    """The request asks this model for a reasoning effort (not none, not off)."""
    value = thinking_value(route, thinking)
    return value is not None and value not in NO_THOUGHT


def reasoning_body(route: ChatModel, thinking: bool | str | None) -> dict[str, Any] | None:
    """``{"effort": ...}`` or ``{"enabled": false}``; None sends nothing."""
    value = thinking_value(route, thinking)
    if value == "off":
        return {"enabled": False}
    if value in EFFORTS:
        return {"effort": value}
    return None
