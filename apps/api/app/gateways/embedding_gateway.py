"""Embedding gateway — product alias only."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import logging
import struct
from enum import Enum
from typing import Any
from uuid import UUID

from litellm import (
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    PermissionDeniedError,
    Timeout,
    UnprocessableEntityError,
    aembedding,
)

from app.core.aio import gather_or_cancel
from app.core.config import Settings
from app.core.redis import REDIS_FAILURES, REDIS_OR_DECODE_FAILURES, get_redis_client
from app.core.vectors import EMBEDDING_DIM
from app.gateways import llm_spend, mock_llm
from app.gateways.openrouter_privacy import provider_preferences
from app.models.model_catalog import get as get_model

logger = logging.getLogger(__name__)

# Per-user, per-query embedding cache namespace. Shared by memory semantic
# recall and attachment RAG so a single chat turn embeds the query once, not
# twice (each used to call embed_text independently on the same query text).
_EMBED_CACHE_PREFIX = "memembed"


def _embed_cache_key(user_id: UUID, query: str) -> str:
    digest = hashlib.sha256(query.strip().lower().encode()).hexdigest()[:32]
    return f"{_EMBED_CACHE_PREFIX}:{user_id}:{digest}"


def _mock_vector() -> list[float]:
    # Deterministic tiny vector padded to the pgvector column dimension so
    # dev/mock mode exercises the full RAG pipeline (has_chunks_for_chat /
    # search_semantic require embedding IS NOT NULL). Zero-fill keeps the
    # signal in the first 8 dims; the rest are zero so cosine similarity is
    # driven by the meaningful dims only.
    seed = [0.1] * 8
    return seed + [0.0] * (EMBEDDING_DIM - len(seed))


def _input_index(item: Any) -> int:
    try:
        return int(item["index"])
    except (KeyError, TypeError, ValueError):
        return 0  # a stable sort keeps the provider's order


class _Failed(Enum):
    """Why a request gave no vectors, which decides what the batch does next."""

    # The provider refused the request's input (a 400 or 422, or an answer that cannot be
    # matched to its inputs): one text may be at fault, so the batch goes one at a time.
    INPUT = "input"
    # Rate limit, a 5xx, a dropped connection: the batch is tried again after a wait.
    TRANSIENT = "transient"
    # No answer in time, no key, or a key or model the provider refuses: trying again now,
    # or one text at a time, cannot change the answer. The caller decides what comes later.
    FINAL = "final"


class EmbeddingUnavailableError(Exception):
    """The provider did not embed a batch (a timeout, an outage past its retries, a key or
    model it refuses), so nothing is stored as if the rest were done. Each caller decides
    what follows: a document's or a chat's index job raises and the worker tries it again;
    memory, whose text is already saved, leaves the vectors to a later pass's backfill. A
    refused input is no such failure: that text is None in its slot."""


# Provider errors about the request's input, not the provider's health.
_INPUT_ERRORS: tuple[type[Exception], ...] = (BadRequestError, UnprocessableEntityError)
# Answers a retry cannot change: no answer in time, a key revoked, a model not there.
_FINAL_ERRORS: tuple[type[Exception], ...] = (
    TimeoutError,
    Timeout,
    AuthenticationError,
    NotFoundError,
    PermissionDeniedError,
)
# A batch that failed for the provider's health is tried this many times in all.
_BATCH_ATTEMPTS = 3
_BATCH_RETRY_BASE_S = 1.0
_BATCH_RETRY_FACTOR = 4.0


async def _embed_request(settings: Settings, texts: list[str]) -> list[list[float]] | _Failed:
    """One provider request for ``texts``: vectors in input order, or why it failed."""
    if mock_llm.should_mock_llm(settings):
        return [_mock_vector() for _ in texts]

    route = get_model("embedding-model")
    api_key = getattr(settings, route.api_key_field, "")
    if not api_key:
        return _Failed.FINAL

    # No retries inside LiteLLM or the provider SDK: ``_embed_batch`` decides.
    kwargs: dict[str, Any] = {"api_key": api_key, "num_retries": 0, "max_retries": 0}
    if route.api_base:
        kwargs["api_base"] = route.api_base
    if route.model.startswith("openrouter/"):
        kwargs["extra_body"] = {"provider": provider_preferences()}

    cap = settings.embedding_input_max_chars
    try:
        async with asyncio.timeout(settings.background_llm_timeout_seconds):
            response = await aembedding(
                model=route.model, input=[text[:cap] for text in texts], **kwargs
            )
        llm_spend.meter_model_call(route.id, response)
        # Providers may answer out of order; each item carries its input index.
        rows = sorted(response.data, key=_input_index)
        vectors = [list(item["embedding"]) for item in rows]
    except _FINAL_ERRORS as exc:
        logger.warning("Embedding failed for good inputs=%d (%s)", len(texts), type(exc).__name__)
        return _Failed.FINAL
    except _INPUT_ERRORS:
        logger.warning("Embedding refused its input inputs=%d", len(texts), exc_info=True)
        return _Failed.INPUT
    except Exception:
        logger.exception("Embedding failed")
        return _Failed.TRANSIENT
    if len(vectors) != len(texts):
        logger.error("Embedding returned %d vectors for %d inputs", len(vectors), len(texts))
        return _Failed.INPUT
    return vectors


async def embed_text(settings: Settings, text: str) -> list[float] | None:
    vectors = await _embed_request(settings, [text])
    return vectors[0] if isinstance(vectors, list) else None


async def _embed_batch(settings: Settings, batch: list[str]) -> list[list[float] | None]:
    """One batch's vectors. A refused input sends the batch one text at a time, so one bad
    text cannot void the rest; a rate limit or 5xx retries the whole batch after a wait;
    one the provider will not answer raises ``EmbeddingUnavailableError``. One text at a
    time, a provider outage cost 64 requests of up to a minute each per batch, past the
    job's own timeout (audit, 2026-11-25)."""
    for attempt in range(_BATCH_ATTEMPTS):
        if attempt:
            await asyncio.sleep(_BATCH_RETRY_BASE_S * _BATCH_RETRY_FACTOR ** (attempt - 1))
        vectors = await _embed_request(settings, batch)
        if isinstance(vectors, list):
            return list(vectors)
        if vectors is _Failed.INPUT:
            if len(batch) == 1:
                return [None]
            return [await _embed_one(settings, text) for text in batch]
        if vectors is _Failed.FINAL:
            break
    raise EmbeddingUnavailableError(f"embedding failed for a batch of {len(batch)}")


async def _embed_one(settings: Settings, text: str) -> list[float] | None:
    """One text of a batch that had a refused input: None when it is the refused one; a
    provider failure here is the provider's, and raises like the batch's."""
    vectors = await _embed_request(settings, [text])
    if isinstance(vectors, list):
        return vectors[0]
    if vectors is _Failed.INPUT:
        return None
    raise EmbeddingUnavailableError("embedding failed for one text")


async def embed_many(
    settings: Settings,
    texts: list[str],
    *,
    concurrency: int,
) -> list[list[float] | None]:
    """Embed ``texts`` in requests of ``embedding_batch_size`` inputs, at most
    ``concurrency`` requests in flight.

    Results are in input order; a text the provider refused is None in its slot and the
    caller decides whether to drop it. A batch the provider did not embed raises
    ``EmbeddingUnavailableError`` (``_embed_batch``); the caller decides whether its job
    retries (``EmbeddingUnavailableError``).
    """
    semaphore = asyncio.Semaphore(max(1, concurrency))
    size = max(1, settings.embedding_batch_size)
    batches = [texts[start : start + size] for start in range(0, len(texts), size)]

    async def _batch(batch: list[str]) -> list[list[float] | None]:
        async with semaphore:
            return await _embed_batch(settings, batch)

    results = await gather_or_cancel(*(_batch(batch) for batch in batches))
    return [vector for batch in results for vector in batch]


# Cached query vectors are packed little-endian float32, base64 text (the Redis
# client decodes replies as str). 1536 dims is 8 KB, against about 30 KB as JSON
# floats; pgvector stores float4, so nothing is lost that a search would use.
_PACKED_PREFIX = "f32:"
_FLOAT32_BYTES = 4


def parse_embedding(raw: str | None) -> list[float] | None:
    """Read a cached vector: packed float32, or the JSON list entries written before it.

    The JSON branch serves entries cached by the release before packed vectors; it
    can go once ``memory_query_embed_cache_ttl`` has passed after that deploy.
    """
    if not raw:
        return None
    if raw.startswith(_PACKED_PREFIX):
        return _unpack(raw[len(_PACKED_PREFIX) :])
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [float(x) for x in data]
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    return None


def _unpack(encoded: str) -> list[float] | None:
    try:
        packed = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        return None
    if not packed or len(packed) % _FLOAT32_BYTES:
        return None
    return list(struct.unpack(f"<{len(packed) // _FLOAT32_BYTES}f", packed))


def serialize_embedding(vec: list[float]) -> str:
    packed = struct.pack(f"<{len(vec)}f", *vec)
    return _PACKED_PREFIX + base64.b64encode(packed).decode("ascii")


async def get_or_embed_query(
    settings: Settings,
    user_id: UUID,
    query: str,
    *,
    embed_timeout: float | None = None,
) -> list[float] | None:
    """Embed ``query`` once per (user, query): a shared Redis cache, and one request in
    flight per process.

    Memory recall, chat-history recall and document search start together on a turn, and
    each used to miss the cache before any had embedded: two or three paid requests for
    one question. Now concurrent callers await the same request. ``embed_timeout`` bounds
    how long this caller waits for it; the request itself runs on (bounded by
    ``background_llm_timeout_seconds``) and fills the cache for the next turn. Cache
    failures degrade to a direct embed (never block the turn on Redis).
    """
    q = query.strip()
    if not q:
        return None
    key = _embed_cache_key(user_id, q)
    flight_key = (asyncio.get_running_loop(), key)
    task = _in_flight.get(flight_key)
    if task is None:
        task = asyncio.ensure_future(_cached_or_embedded(settings, key, q))
        _in_flight[flight_key] = task
        task.add_done_callback(lambda _done: _in_flight.pop(flight_key, None))
    try:
        # asyncio.timeout(None) disables the timeout: the warm path waits it out.
        async with asyncio.timeout(embed_timeout):
            return await asyncio.shield(task)
    except TimeoutError:
        logger.debug("Embed call outlasted this caller's wait")
        return None


_in_flight: dict[tuple[asyncio.AbstractEventLoop, str], asyncio.Future[list[float] | None]] = {}


async def _cached_or_embedded(settings: Settings, key: str, query: str) -> list[float] | None:
    try:
        cached = await get_redis_client().get(key)
        if cached is not None:
            raw = cached if isinstance(cached, str) else cached.decode()
            parsed = parse_embedding(raw)
            if parsed:
                return parsed
    except REDIS_OR_DECODE_FAILURES:
        logger.debug("Embed cache read failed; falling back to live embed", exc_info=True)
    try:
        vec = await embed_text(settings, query)
    except Exception:
        # The provider's own failures are logged and answered inside ``_embed_request``:
        # what reaches here is unexpected.
        logger.warning("Embed call failed", exc_info=True)
        return None
    if vec:
        try:
            await get_redis_client().set(
                key,
                serialize_embedding(vec),
                ex=max(60, settings.memory_query_embed_cache_ttl),
            )
        except REDIS_FAILURES:
            logger.debug("Embed cache write failed", exc_info=True)
    return vec
