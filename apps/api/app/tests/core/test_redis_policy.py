"""Boot refuses an evicting Redis in production and warns about one elsewhere."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError

from app.core import redis_policy
from app.tests.fakes import isolated_settings


def _redis(reply: object = None, error: BaseException | None = None) -> MagicMock:
    redis = MagicMock()
    redis.config_get = AsyncMock(return_value=reply, side_effect=error)
    return redis


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply, policy",
    [
        ({"maxmemory-policy": "noeviction"}, "noeviction"),
        ({"maxmemory-policy": "allkeys-lru"}, "allkeys-lru"),
        ({b"maxmemory-policy": b"x"}, None),
        ({"maxmemory-policy": b"Volatile-TTL"}, "volatile-ttl"),
        ({}, None),
        (None, None),
    ],
)
async def test_read_eviction_policy(reply: object, policy: str | None) -> None:
    assert await redis_policy.read_eviction_policy(_redis(reply)) == policy


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [ResponseError("unknown command 'CONFIG'"), RedisConnectionError("down"), TimeoutError()],
)
async def test_a_policy_redis_will_not_tell_is_no_boot_failure(
    error: BaseException, caplog: pytest.LogCaptureFixture
) -> None:
    """Upstash may refuse CONFIG GET, and Redis may be down at boot: neither stops it."""
    settings = isolated_settings(environment="production")
    with caplog.at_level(logging.INFO, logger="app.core.redis_policy"):
        await redis_policy.check_eviction_policy(_redis(error=error), settings)
    assert "not readable" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "policy", ["allkeys-lru", "volatile-lru", "allkeys-random", "volatile-ttl"]
)
async def test_production_refuses_an_evicting_redis(policy: str) -> None:
    settings = isolated_settings(environment="production")
    with pytest.raises(RuntimeError, match=f"maxmemory-policy is '{policy}'"):
        await redis_policy.check_eviction_policy(_redis({"maxmemory-policy": policy}), settings)


@pytest.mark.asyncio
async def test_development_warns_about_an_evicting_redis(caplog: pytest.LogCaptureFixture) -> None:
    settings = isolated_settings(environment="development")
    with caplog.at_level(logging.WARNING, logger="app.core.redis_policy"):
        await redis_policy.check_eviction_policy(
            _redis({"maxmemory-policy": "allkeys-lru"}), settings
        )
    assert "noeviction" in caplog.text


@pytest.mark.asyncio
async def test_noeviction_boots_quietly(caplog: pytest.LogCaptureFixture) -> None:
    settings = isolated_settings(environment="production")
    with caplog.at_level(logging.INFO, logger="app.core.redis_policy"):
        await redis_policy.check_eviction_policy(
            _redis({"maxmemory-policy": "noeviction"}), settings
        )
    assert caplog.text == ""
