"""A test on the configured Redis never queues into the developer's job stream."""

from __future__ import annotations

import pytest

from app.core.jobs import delayed, queue


@pytest.mark.usefixtures("real_redis")
def test_real_redis_tests_queue_jobs_on_their_own_keys() -> None:
    """The carry-over tests' welcome emails reached the dev worker (2,512 warnings)."""
    assert queue.JOBS_STREAM.startswith("test:jobs:")
    assert delayed.DELAYED_ZSET == f"{queue.JOBS_STREAM}:delayed"


def test_other_tests_keep_the_named_stream() -> None:
    assert queue.JOBS_STREAM == "recall:jobs"
