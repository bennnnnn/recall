"""A test on the configured Redis never queues into the developer's job stream."""

from __future__ import annotations

import sys

import pytest

from app.core.jobs import delayed, queue


@pytest.mark.usefixtures("real_redis")
def test_real_redis_tests_hold_every_job_key_of_their_own() -> None:
    """The carry-over tests' welcome emails reached the dev worker (2,512 warnings), and a
    deleted account's purge read the dev stream (``admin`` imports the names by value)."""
    assert queue.JOBS_STREAM.startswith("test:jobs:")
    assert delayed.DELAYED_ZSET == f"{queue.JOBS_STREAM}:delayed"
    for name, module in sys.modules.items():
        if module is not None and name.startswith("app.core.jobs"):
            assert getattr(module, "JOBS_STREAM", queue.JOBS_STREAM) == queue.JOBS_STREAM, name
            assert getattr(module, "DELAYED_ZSET", delayed.DELAYED_ZSET) == delayed.DELAYED_ZSET


def test_other_tests_keep_the_named_stream() -> None:
    assert queue.JOBS_STREAM == "recall:jobs"
