"""What each model call cost, added to the global spend counter.

Every completion and embedding passes through a gateway, so this is the one
place that prices them all: what OpenRouter says it charged (``usage.cost``: the
endpoint that served the call, its cache reads and writes included), or, for a call
that reported none (a stream cut off before its usage chunk), catalog price x the
tokens, at the price of the model that ran the call. Memory jobs, titles, compression,
follow-up questions, OCR, embeddings, the query classifiers, a chat turn's tool
selection rounds and every attempt of its reply's stream are all metered here,
whether or not the turn then saves a reply: a turn stopped, refused or failed
after its calls ran was billed for them. A stream attempt's bill is also added to
the turn's usage when the reply kept it, which finalize charges to the user's own
quota (``modules/chat/turn_settle``); nothing is counted twice.

Every call metered while a chat turn runs is also added to that turn's spend
(``core/turn_spend``): its reply's calls, and the read and side readers (the Decider,
the formal, figure, chart and money readers) that charge no usage of the turn's, so
finalize can log and save what the whole turn cost without charging those calls'
tokens to the user's quota. A reported cost that is no model call (a scan's Mathpix OCR,
``meter_reported_cost``) joins it here too; other paid calls (a search, a photo lookup, a
picture) join it in ``core/spend_counter.record_global_spend``.

The write runs on its own task, so it never adds latency to the call it
measured or loses its result to the caller's deadline. Best-effort: a failed
write is logged.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping

from app.core.background_tasks import create_background_task
from app.core.redis import get_redis_client
from app.core.spend_counter import record_global_spend
from app.core.turn_spend import add_to_turn_spend
from app.gateways.stream_signals import CONTENT_FILTER, REQUEST_FAULT, StreamAttempt
from app.gateways.stream_usage import (
    CACHE_DETAILS,
    CATALOG,
    COST,
    ESTIMATED,
    SIDE_CACHE,
    SIDE_CATALOG,
    SIDE_COST,
    SIDE_ESTIMATED,
    SIDE_INPUT,
    apply_usage,
    merge_attempt_usage,
    nano_usd,
    reported_cost_usd,
    usd,
)
from app.models.model_catalog import estimate_cost_usd

logger = logging.getLogger(__name__)

# The counter is one INCRBY; a Redis this slow is already failing other calls.
_RECORD_TIMEOUT_SECONDS = 2.0
# A rough count for a prompt the provider ran but reported no usage for.
_CHARS_PER_TOKEN = 4
# Failures where the provider ran nothing (``stream_signals.provider_fault``); a request
# OpenRouter answers with an error, a content filter's 403 included, is not charged.
_UNBILLED_CAUSES = frozenset({REQUEST_FAULT, CONTENT_FILTER, "rate_limit", "connection", "server"})


def _tokens(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, value)


def response_cost_usd(alias: str, response: object) -> float:
    """What the response says it was charged, else catalog price x its token usage; 0
    when neither is known."""
    reported = reported_cost_usd(response)
    if reported is not None:
        return reported
    usage = getattr(response, "usage", None)
    input_tokens = _tokens(getattr(usage, "prompt_tokens", None))
    output_tokens = _tokens(getattr(usage, "completion_tokens", None))
    if not input_tokens and not output_tokens:
        return 0.0
    cost = estimate_cost_usd(alias, input_tokens=input_tokens, output_tokens=output_tokens)
    return cost or 0.0


def meter_model_call(alias: str, response: object) -> None:
    """Add one provider response's cost to today's global spend, off the call's path."""
    _meter(alias, response_cost_usd(alias, response))


def charge_response(alias: str, response: object, usage: dict[str, int] | None) -> None:
    """One whole response's bill: its tokens and cost (reported, else catalog) onto the
    caller's ``usage`` (a turn's own: finalize logs it and adds it to ``usage_daily``), and
    the cost to today's spend, everyone's and the user's, as the call ends: through
    ``meter_model_call``, the one meter every whole response goes through (the evals patch it
    to price a run without counting it).

    A whole response is never the turn's reply (that one streams), so its prompt-cache
    counts go under ``SIDE_CACHE``, not the reply's ``cached_input``/``cache_write``, and
    every such call logs one ``call_cache`` line under its own model, its input beside them."""
    call: dict[str, int] = {}
    apply_usage(call, response)
    cache = {key: call.pop(key) for key, _field in CACHE_DETAILS if key in call}
    # Every call, a miss included: ``context_cache_eval logs`` reads each model's share of
    # input read from the cache only with the input beside it.
    if call.get("input"):
        logger.info(
            "call_cache model=%s input_tokens=%s cached_input_tokens=%s cache_write_tokens=%s",
            alias,
            call["input"],
            cache.get("cached_input", 0),
            cache.get("cache_write", 0),
        )
    if usage is not None:
        for key, count in call.items():
            usage[key] = usage.get(key, 0) + count
        if cache:
            usage[SIDE_CACHE] = usage.get(SIDE_CACHE, 0) + sum(cache.values())
        if call.get("input"):
            usage[SIDE_INPUT] = usage.get(SIDE_INPUT, 0) + call["input"]
        cost = call.get(COST)
        if cost is None:
            cost = nano_usd(response_cost_usd(alias, response))
            usage[COST] = usage.get(COST, 0) + cost
            for key in (ESTIMATED, SIDE_ESTIMATED):
                usage[key] = usage.get(key, 0) + 1
        tokens = getattr(response, "usage", None)
        catalog = nano_usd(
            estimate_cost_usd(
                alias,
                input_tokens=_tokens(getattr(tokens, "prompt_tokens", None)),
                output_tokens=_tokens(getattr(tokens, "completion_tokens", None)),
            )
            or 0.0
        )
        for key, amount in ((CATALOG, catalog), (SIDE_COST, cost), (SIDE_CATALOG, catalog)):
            usage[key] = usage.get(key, 0) + amount
    meter_model_call(alias, response)


def billed_tokens(
    usage: Mapping[str, int], prompt_chars: int, cause: str | None, text_chars: int = 0
) -> tuple[int, int] | None:
    """(input, output) tokens one chat stream attempt was billed: what the provider
    reported, or, when it reported none and likely ran the prompt, the prompt's estimate
    and the text it streamed (a Stop or a cut ends the stream before its usage chunk).
    None when the provider refused it before running anything (a 4xx, a rate limit, no
    connection, a server error) and reported nothing. A stop (no cause) did run."""
    input_tokens = _tokens(usage.get("input"))
    output_tokens = _tokens(usage.get("output"))
    if "output" not in usage:
        output_tokens = max(0, text_chars) // _CHARS_PER_TOKEN
    if not input_tokens:
        if not output_tokens and cause in _UNBILLED_CAUSES:
            return None
        # An attempt cut off mid-thought has only its reasoning estimated: it read the prompt.
        input_tokens = max(0, prompt_chars) // _CHARS_PER_TOKEN
    return input_tokens, output_tokens


def settle_stream_attempt(
    alias: str,
    attempt_usage: Mapping[str, int],
    prompt_chars: int,
    attempt: StreamAttempt,
    reply_usage: dict[str, int] | None,
) -> None:
    """One chat stream attempt's bill, from its own usage alone (``billed_tokens``):
    counted toward today's spend at its reported cost (else its model's catalog price),
    every attempt, and added to
    the reply's usage (``reply_usage``) when the reply kept any of it.

    The provider billed each attempt whatever the turn did next: a fallback, a retry, one
    cut off by the first-reply cap, one stopped before or during its text, a turn refused
    or failed after the stream ran. A reply the user stopped mid-stream is charged what
    its stream sent, never the shorter text the client says it drew: the usage chunk never
    came, and the turn's usage held only its earlier calls (security review, 2026-11-25)."""
    billed = billed_tokens(attempt_usage, prompt_chars, attempt.cause, attempt.text_chars)
    if billed is None:
        return
    catalog = estimate_cost_usd(alias, input_tokens=billed[0], output_tokens=billed[1]) or 0.0
    estimated = COST not in attempt_usage
    # No usage chunk came: the tokens are estimates, and so is their price.
    cost = catalog if estimated else usd(attempt_usage[COST])
    billed_usage = {
        **attempt_usage,
        "input": billed[0],
        "output": billed[1],
        COST: nano_usd(cost),
        CATALOG: nano_usd(catalog),
    }
    if estimated:
        billed_usage[ESTIMATED] = billed_usage.get(ESTIMATED, 0) + 1
    merge_attempt_usage(reply_usage, billed_usage)
    _meter(alias, cost)


def meter_reported_cost(alias: str, cost: float) -> None:
    """Add a cost the provider reported itself (the Decider's ``usage.cost``)."""
    _meter(alias, max(0.0, cost))


def _meter(alias: str, cost: float) -> None:
    if cost > 0:
        add_to_turn_spend(nano_usd(cost))
        create_background_task(_record(alias, cost), name="model_spend")


async def _record(alias: str, cost: float) -> None:
    try:
        async with asyncio.timeout(_RECORD_TIMEOUT_SECONDS):
            # Already the turn's: ``_meter`` added it as the call ended.
            await record_global_spend(get_redis_client(), cost, in_turn=False)
    except Exception:
        logger.warning("Model spend not recorded alias=%s usd=%.6f", alias, cost, exc_info=True)
