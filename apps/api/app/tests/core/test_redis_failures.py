"""What a fail-open Redis guard catches, and the level it logs at (``core/redis``)."""

import logging

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.redis import REDIS_FAILURES, REDIS_OR_DECODE_FAILURES, redis_failure_level
from app.exceptions import RedisUnavailableError


@pytest.mark.parametrize(
    "exc",
    [
        RedisConnectionError("down"),
        RedisTimeoutError("slow"),
        ResponseError("WRONGTYPE"),
        ConnectionResetError("reset"),
        TimeoutError("wait_for"),
        RedisUnavailableError(),
    ],
)
def test_an_outage_is_caught_and_logged_quietly(exc: BaseException) -> None:
    assert isinstance(exc, REDIS_FAILURES)
    assert redis_failure_level(exc) == logging.DEBUG


@pytest.mark.parametrize(
    "exc", [TypeError("bad"), AttributeError("missing"), KeyError("k"), NameError("n")]
)
def test_a_bug_is_not_an_outage(exc: BaseException) -> None:
    assert not isinstance(exc, REDIS_FAILURES)
    assert redis_failure_level(exc) == logging.WARNING


def test_only_the_decode_tuple_catches_a_value_it_could_not_read() -> None:
    bad = ValueError("not JSON")
    assert isinstance(bad, REDIS_OR_DECODE_FAILURES)
    assert not isinstance(bad, REDIS_FAILURES)
