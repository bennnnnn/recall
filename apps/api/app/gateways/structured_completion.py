"""Structured model completion, schema recovery and bounded fallback.

Output that does not parse or fit its schema is never used. It is logged at
WARNING with the alias and the schema, and counted per UTC day in Redis
(``structured_invalid:<day>``, one field per alias and schema), so a model that
starts returning bad JSON shows up instead of silently dropping work.
"""

import asyncio
import logging
import time
from datetime import UTC, datetime
from typing import cast, get_args, get_origin

from pydantic import BaseModel

from app.core.background_tasks import create_background_task
from app.core.config import Settings
from app.core.redis import get_redis_client, redis_failure_level
from app.core.redis_counters import hincr_with_ttl
from app.gateways import llm_spend, mock_llm, provider_call
from app.gateways.content_filter import log_filtered
from app.gateways.model_output import parse_model_json
from app.gateways.prompt_cache import with_instructions_breakpoint
from app.gateways.stream_signals import CONTENT_FILTER, provider_fault
from app.models import model_catalog

logger = logging.getLogger(__name__)

# A day's counts outlive it long enough to read yesterday's, then expire.
_INVALID_COUNT_TTL_SECONDS = 60 * 60 * 48
_INVALID_COUNT_TIMEOUT_SECONDS = 2.0
# A provider that refuses (rate-limited upstream, or a server error) answers in about 0.3 s,
# so even a caller with its own deadline has time for the fallback. Qwen was refused on
# nearly every follow-up chip, claim check and referent read of the owner's 2026-11-11 test.
# A content filter (Alibaba's 403 on a Qwen reply) answers as fast, and the backup is
# another provider's model.
_REFUSALS = frozenset({"rate_limit", "server", CONTENT_FILTER})
# The fallback answers in about 0.7 s: it is asked only with this much of the budget left.
_REFUSAL_FALLBACK_MIN_SECONDS = 0.8


def invalid_output_key(day: datetime | None = None) -> str:
    return f"structured_invalid:{(day or datetime.now(UTC)).date().isoformat()}"


def _invalid_output(model_alias: str, schema: type[BaseModel], reason: str) -> None:
    """Log and count one structured reply that was thrown away."""
    logger.warning(
        "Structured completion: %s alias=%s schema=%s", reason, model_alias, schema.__name__
    )
    create_background_task(
        _count_invalid(f"{model_alias}:{schema.__name__}"), name="structured_invalid"
    )


async def _count_invalid(field: str) -> None:
    try:
        async with asyncio.timeout(_INVALID_COUNT_TIMEOUT_SECONDS):
            await hincr_with_ttl(
                get_redis_client(), invalid_output_key(), field, 1, _INVALID_COUNT_TTL_SECONDS
            )
    except Exception as exc:  # a background counter: nothing waits on it
        logger.log(
            redis_failure_level(exc),
            "structured invalid count not recorded field=%s",
            field,
            exc_info=True,
        )


def _list_field_name(schema: type[BaseModel]) -> str | None:
    """Name of the schema's first list-typed field, if any (for bare-list wrapping)."""
    for name, field in schema.model_fields.items():
        ann = field.annotation
        if get_origin(ann) is list or any(get_origin(a) is list for a in get_args(ann)):
            return name
    return None


def _seconds_after_refusal(exc: BaseException, budget: float, started: float) -> float | None:
    """What is left of a foreground caller's budget after its model refused at once (a
    rate limit, a server error, a content filter); None when the failure was no refusal (a
    timeout, a bad request) or too little is left."""
    if provider_fault(exc) not in _REFUSALS:
        return None
    left = budget - (time.monotonic() - started)
    return left if left >= _REFUSAL_FALLBACK_MIN_SECONDS else None


def fallback_alias(settings: Settings, primary: str) -> str | None:
    """The alias to retry against when the primary background model is down.

    Returns None when mock mode is on, when the primary IS the fallback (don't retry
    against itself), or when no fallback lane runs on another model than the primary's.
    The alias is a routing lane (``models/routing_lanes.py``) on another model than the
    primary's (``model_catalog.structured_fallback_for``).
    """
    if mock_llm.should_mock_llm(settings):
        return None
    return model_catalog.structured_fallback_for(primary)


async def _complete_structured_once[T: BaseModel](
    *,
    settings: Settings,
    model_alias: str,
    messages: list[dict[str, str]],
    schema: type[T],
    max_tokens: int,
    timeout_seconds: float | None = None,
    usage: dict[str, int] | None = None,
    fixed_instructions: bool = True,
) -> T | None:
    """One structured attempt. Raises on provider outage; returns None on bad output."""
    route = provider_call.resolve_route(model_alias)
    # No thinking pass: a reasoning model can spend the whole max_tokens on it.
    kwargs = provider_call.litellm_kwargs(
        settings, route, thinking=False
    )  # no key: ModelUnavailable
    timeout = (
        settings.background_llm_timeout_seconds if timeout_seconds is None else timeout_seconds
    )
    async with asyncio.timeout(timeout):
        response = await provider_call.acompletion(  # provider/network errors propagate for retry
            model=route.model,
            messages=with_instructions_breakpoint(
                messages,
                route,
                enabled=settings.prompt_cache_breakpoints_enabled and fixed_instructions,
            ),
            max_tokens=max_tokens,
            response_format={"type": "json_object"},
            **kwargs,
        )
    llm_spend.charge_response(model_alias, response, usage)
    choice = response.choices[0]
    content = choice.message.content or "{}"
    try:
        data = parse_model_json(content)
    except ValueError:
        # Why, never what: a cut reply (finish=length) wants more tokens, anything else a
        # fallback (11 picture reads in two days, 2026-12-12, could not tell which).
        finish = getattr(choice, "finish_reason", None)
        _invalid_output(model_alias, schema, f"bad JSON finish={finish} chars={len(content)}")
        return None  # the call succeeded; only fallback_on_invalid asks again
    # Models occasionally return a bare array for a single-list schema; wrap it.
    if isinstance(data, list):
        list_field = _list_field_name(schema)
        if list_field is None:
            _invalid_output(model_alias, schema, "bare list for a schema with no list field")
            return None
        data = {list_field: data}
    try:
        return schema.model_validate(data)
    except Exception:
        # A schema may keep what validates of a reply that does not, whole.
        salvage = getattr(schema, "salvage_partial", None)
        if callable(salvage) and isinstance(data, dict):
            partial = salvage(data)
            if partial is not None:
                # Counts only: the dropped items may be the user's own words.
                logger.warning(
                    "Structured completion: kept part of a reply alias=%s schema=%s dropped=%s",
                    model_alias,
                    schema.__name__,
                    getattr(partial, "dropped", "some"),
                )
                return cast(T, partial)
        _invalid_output(model_alias, schema, "schema validation failed")
        return None


async def complete_structured[T: BaseModel](
    *,
    settings: Settings,
    model_alias: str,
    messages: list[dict[str, str]],
    schema: type[T],
    max_tokens: int = 256,
    timeout_seconds: float | None = None,
    usage: dict[str, int] | None = None,
    allow_fallback: bool = True,
    fallback_on_invalid: bool = False,
    quiet_timeout: bool = False,
    refusal_fallback: bool = True,
    fixed_instructions: bool = True,
) -> T | None:
    """One structured reply, validated against ``schema``; None when there is none.
    ``fixed_instructions``: False when the system message is this call's own (no cache mark).

    ``allow_fallback``: a provider failure asks the background fallback model once.
    Off (a foreground caller keeps its own deadline), only a refusal does, in what is
    left of ``timeout_seconds``, unless ``refusal_fallback`` is off: a shadow read that
    measures its own model, or a caller that asks a backup of its own.
    ``fallback_on_invalid``: so does output that does not parse or validate, even
    with ``allow_fallback`` off.
    ``quiet_timeout``: a call nothing waits on (a shadow read) logs running out of time at
    info, without a traceback, so a slow provider is no error report per call.
    """
    if mock_llm.should_mock_llm(settings):
        return None
    fallback = fallback_alias(settings, model_alias)
    budget = settings.background_llm_timeout_seconds if timeout_seconds is None else timeout_seconds
    started = time.monotonic()

    async def ask(alias: str, seconds: float | None = timeout_seconds) -> T | None:
        return await _complete_structured_once(
            settings=settings,
            model_alias=alias,
            messages=messages,
            schema=schema,
            max_tokens=max_tokens,
            timeout_seconds=seconds,
            usage=usage,
            fixed_instructions=fixed_instructions,
        )

    async def ask_fallback(alias: str, seconds: float | None = timeout_seconds) -> T | None:
        try:
            return await ask(alias, seconds)
        except TimeoutError:
            # Common in a rate-limit episode, when a refusal left it little time: no traceback.
            logger.info("Background LLM fallback %s ran out of time", alias)
            return None
        except Exception as exc:
            if provider_fault(exc) == CONTENT_FILTER:
                log_filtered(alias, "structured", "fallback, no answer")
            else:
                logger.exception("Background LLM fallback %s also failed", alias)
            return None

    try:
        result = await ask(model_alias)
    except Exception as exc:
        if quiet_timeout and isinstance(exc, TimeoutError):
            logger.info("Background LLM %s ran out of time", model_alias)
            return None
        fault = provider_fault(exc)
        if fault == CONTENT_FILTER:
            log_filtered(model_alias, "structured")
        if fallback is not None and allow_fallback:
            logger.warning(
                "Background LLM %s unavailable (%s); retrying with fallback %s",
                model_alias,
                fault,
                fallback,
            )
            return await ask_fallback(fallback)
        refused_left = _seconds_after_refusal(exc, budget, started) if refusal_fallback else None
        if fallback is not None and (left := refused_left):
            logger.warning(
                "Background LLM %s refused (%s); asking %s in the %.1f s left",
                model_alias,
                fault,
                fallback,
                left,
            )
            return await ask_fallback(fallback, left)
        if fault == CONTENT_FILTER:  # the provider's filter, no failure of ours: no error report
            logger.warning("Background LLM %s filtered; no fallback for this call", model_alias)
            return None
        logger.exception("Background LLM %s failed; no fallback for this call", model_alias)
        return None
    if result is not None or fallback is None or not fallback_on_invalid:
        return result
    logger.warning(
        "Background LLM %s returned invalid %s; retrying with fallback %s",
        model_alias,
        schema.__name__,
        fallback,
    )
    return await ask_fallback(fallback)
