"""Tokens a provider reports for a call: prompt, completion and its prompt cache, and
what the call was charged."""

import math
from typing import Any

from app.core.turn_spend import nano_usd as nano_usd
from app.core.turn_spend import usd as usd

# Of the prompt tokens: those the provider read from its prompt cache, and those it
# wrote to it (LiteLLM's names for OpenRouter's usage.prompt_tokens_details).
CACHE_DETAILS = (("cached_input", "cached_tokens"), ("cache_write", "cache_write_tokens"))
# What the calls were charged, in billionths of a dollar: OpenRouter's ``usage.cost``, the
# endpoint's own price with its cache reads and writes (a catalog price is a guess: on
# 2026-12-19 DeepSeek's fastest endpoints cost four times its catalog price), or the
# catalog's estimate for a call that reported none (``llm_spend``).
COST = "cost_nano_usd"
# Of those calls, how many reported no cost and were priced from the catalog: a turn with
# any is no measure of how far the catalog drifted from what the endpoints charge.
ESTIMATED = "cost_estimated_calls"
# The catalog's price for those calls, each priced at its own model's rate (a tool round
# on Claude beside a DeepSeek reply): what the charge is compared with to see a drift.
CATALOG = "catalog_nano_usd"
# The prompt-cache tokens (read and written) of a turn's side calls (a tool selection, a
# lesson card, a formal reading), kept apart from ``cached_input`` and ``cache_write``,
# which are the reply's: the turn's log names the reply's model, and another model's cache
# under that name would read as the reply's.
SIDE_CACHE = "side_cache_tokens"
# Of ``input``: the side calls' share, so the reply's own input (and its cache share) can be
# read apart; ``input`` keeps the whole turn's for the token quota.
SIDE_INPUT = "side_input_tokens"
# Of ``COST``, ``CATALOG`` and ``ESTIMATED``: the side calls' share, so the turn's log can
# name the reply's own charge and catalog price, one model's, beside the whole turn's.
SIDE_COST = "side_cost_nano_usd"
SIDE_CATALOG = "side_catalog_nano_usd"
SIDE_ESTIMATED = "side_estimated_calls"
# What a usage holds beside its token counts.
COST_KEYS = (COST, ESTIMATED, CATALOG, SIDE_COST, SIDE_CATALOG, SIDE_ESTIMATED)


def reported_cost_usd(source: Any) -> float | None:
    """The cost a response or stream chunk reports (``usage.cost``); None when it has none,
    or one no bill can be (negative, not a number): the catalog prices that call instead."""
    cost = getattr(getattr(source, "usage", None), "cost", None)
    if isinstance(cost, bool) or not isinstance(cost, int | float) or not math.isfinite(cost):
        return None
    return float(cost) if cost >= 0 else None


def apply_usage(usage: dict[str, int] | None, source: Any) -> None:
    """Add a stream chunk's or a whole response's reported tokens onto ``usage``."""
    if usage is None:
        return
    source_usage = getattr(source, "usage", None)
    if not source_usage:
        return
    prompt = getattr(source_usage, "prompt_tokens", None)
    completion = getattr(source_usage, "completion_tokens", None)
    if prompt is not None:
        usage["input"] = usage.get("input", 0) + int(prompt)
    if completion is not None:
        usage["output"] = usage.get("output", 0) + int(completion)
    details = getattr(source_usage, "prompt_tokens_details", None)
    for key, field in CACHE_DETAILS:
        count = getattr(details, field, None)
        if isinstance(count, int) and not isinstance(count, bool) and count > 0:
            usage[key] = usage.get(key, 0) + count
    cost = reported_cost_usd(source)
    if cost is not None:
        usage[COST] = usage.get(COST, 0) + nano_usd(cost)


def merge_attempt_usage(usage: dict[str, int] | None, attempt: dict[str, int]) -> None:
    """Charge the caller for one stream attempt (only an attempt that produced content)."""
    if usage is None:
        return
    usage["input"] = usage.get("input", 0) + attempt.get("input", 0)
    usage["output"] = usage.get("output", 0) + attempt.get("output", 0)
    for key in (*(key for key, _field in CACHE_DETAILS), *COST_KEYS):
        if key in attempt:
            usage[key] = usage.get(key, 0) + attempt[key]
