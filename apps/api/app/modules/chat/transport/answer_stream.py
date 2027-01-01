"""One answer request, its model inputs, tool calls and streaming hooks."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.modules.chat.prompt.prompt_inject import with_note_in_user_line
from app.modules.chat.prompt_constants.voice import VOICE_TURN_NOTE
from app.modules.chat.related.model_prompts import with_question_prefix
from app.modules.chat.transport.stream_health import (
    ReplyHealth,
    StemHostsGate,
)
from app.modules.chat.transport.stream_status import (
    StreamReasoningFn,
    StreamStatusFn,
    thinking_status,
)
from app.modules.chat.turn_deps import ChatTurnDeps
from app.modules.chat.turn_prep import StreamContext


@dataclass
class ReplyRound:
    """One model call of the reply: the tools it carries, and what it leaves behind."""

    tools: list[dict[str, Any]]
    # Goes out before the call's first token: a break after a retracted denial. A retry
    # that went straight to its search wrote none, and its answer's call takes it on.
    lead: str = ""
    # The tool this call must make: the turn's read said its answer is live.
    require: str | None = None
    meta: dict[str, str] = field(default_factory=dict)
    calls: list[dict[str, Any]] = field(default_factory=list)
    # This call, or one before it, asked again a reply that quoted the prompt: no call of
    # this reply is asked again for a quotation once more.
    again: bool = False
    answer_ended: bool = False
    repairing_worked: bool = False
    # A provider's filter cut this call partway, or it recited the prompt: its model, then
    # every other that failed this turn (``_after_a_filter``).
    filtered: tuple[str, ...] | None = None


@dataclass(frozen=True)
class RoundHooks:
    """What every model call of one reply reports to, and asks before it tries a model."""

    health: ReplyHealth
    may_try: Callable[[str], Awaitable[bool]] | None
    on_reasoning: StreamReasoningFn | None
    on_status: StreamStatusFn | None
    # Whether a STEM reply may still ask a model's cheapest hosts, and their rest once they
    # fail (``stem_hosts_gate``).
    stem_hosts: StemHostsGate
    # A STEM reply (``stem_reply``), read once for all its calls.
    stem: bool


def answer_stream(
    deps: ChatTurnDeps,
    settings: Settings,
    ctx: StreamContext,
    reply_round: ReplyRound,
    hooks: RoundHooks,
    usage: dict[str, int],
) -> AsyncIterator[str]:
    """Keep the output instructions local to this request, out of saved history."""
    # A spoken turn's voice note rides in the user's line of each call (``VOICE_TURN_NOTE``).
    messages = ctx.prompt_messages
    if settings.spoken_turn:
        messages = with_note_in_user_line(messages, VOICE_TURN_NOTE)
    elif ctx.wants_follow_ups:
        messages = with_question_prefix(messages)
    return deps.llm.stream_chat_completion(
        settings=settings,
        model_alias=ctx.model,
        messages=messages,
        max_tokens=ctx.max_output_tokens,
        usage=usage,
        fallback_aliases=ctx.fallback_models,
        stream_meta=reply_round.meta,
        on_reasoning=hooks.on_reasoning,
        thinking=ctx.thinking,
        attempts=hooks.health.attempts,
        on_thinking=thinking_status(hooks.on_status, hooks.health.started),
        may_try=hooks.may_try,
        tools=reply_round.tools or None,
        tool_calls=reply_round.calls,
        require_tool=reply_round.require,
        stem=hooks.stem,
        stem_hosts_open=hooks.stem_hosts,
        stem_hosts_rest=hooks.stem_hosts.rest,
    )
