"""Failed jobs, shown without what they carried."""

from __future__ import annotations

import traceback
from typing import Any, cast

import fakeredis.aioredis

from app.core import jobs
from app.core.jobs import admin
from app.core.jobs.admin import ERROR_ELIDED
from app.modules.admin_console import dead_letters

_PRIVATE = "my landlord ernesto"


def _traceback_of(error: Exception) -> str:
    try:
        raise error
    except Exception:
        return traceback.format_exc(limit=-8)


def test_a_traceback_shows_its_exception_and_last_frame_never_its_message() -> None:
    error = _traceback_of(ValueError(f"bad input {_PRIVATE!r}\nsecond line {_PRIVATE}"))

    summary = dead_letters.error_summary(error)

    assert summary.startswith("ValueError at app/tests/modules/admin_console/test_dead_letters.py:")
    assert summary.endswith(" in _traceback_of")
    assert _PRIVATE not in summary and "second" not in summary


def test_a_dotted_exception_name_is_kept() -> None:
    error = (
        "Traceback (most recent call last):\n"
        '  File "/srv/app/app/background/handlers.py", line 88, in run_memory\n'
        "    await extract(payload)\n"
        f"asyncpg.exceptions.UniqueViolationError: duplicate {_PRIVATE}\n"
    )

    assert dead_letters.error_summary(error) == (
        "asyncpg.exceptions.UniqueViolationError at app/background/handlers.py:88 in run_memory"
    )


def test_an_exception_line_that_is_not_a_name_shows_none_of_it() -> None:
    error = (
        "Traceback (most recent call last):\n"
        '  File "/usr/lib/python3.14/json/decoder.py", line 3, in decode\n'
        "    x\n"
        f"{_PRIVATE} said something\n"
    )

    assert dead_letters.error_summary(error) == "an exception at decoder.py:3 in decode"


def test_a_cut_traceback_with_no_frame_names_nothing() -> None:
    error = f"Traceback (most recent call last):\nKeyError: {_PRIVATE}"

    assert dead_letters.error_summary(error) == "an exception"


def test_an_error_the_queue_wrote_shows_its_first_line() -> None:
    assert dead_letters.error_summary("delivered 6 times without finishing\nmore") == (
        "delivered 6 times without finishing"
    )
    assert len(dead_letters.error_summary("x" * 500)) == 120


async def test_recent_reads_the_dead_letters_newest_first(
    fake_redis: fakeredis.aioredis.FakeRedis,
) -> None:
    letters_in = [
        # Not a type the hourly pass replays.
        {"type": "memory", "payload": f'{{"text": "{_PRIVATE}"}}', "error": "boom"},
        # A type it replays, with replays left.
        {"type": "attachment_index", "payload": "{}", "error": "x", "replays": "1"},
        # The same type with none left.
        {"type": "attachment_index", "payload": "{}", "error": "x", "replays": "3"},
        # Refused for good by its handler.
        {"type": "transactional_email", "payload": "{}", "error": "gone", "discarded": "1"},
    ]
    for fields in letters_in:
        await fake_redis.xadd(
            jobs.JOBS_DLQ_STREAM, cast(dict[Any, Any], {**fields, "failed_at": "2001-03-05"})
        )

    letters = await dead_letters.recent(fake_redis)

    assert [(d.job_type, d.discarded, d.replays, d.replays_by_itself) for d in letters] == [
        ("transactional_email", True, "", False),
        ("attachment_index", False, "3", False),
        ("attachment_index", False, "1", True),
        ("memory", False, "", False),
    ]
    assert all(_PRIVATE not in repr(letter) for letter in letters)


def test_a_letter_cut_after_its_last_frame_names_no_frame_and_no_message_word() -> None:
    """Review of #3148: a letter whose last frame's display (its source line) overflowed the
    room the cap leaves, so the cut fell after the last frame it kept: that frame is a
    caller's, and the line after the cut is not the exception's."""
    error = (
        "Traceback (most recent call last):\n"
        '  File "/app/app/core/jobs/worker.py", line 29, in outer\n'
        "    inner()\n"
        f"{ERROR_ELIDED}"
        "quoted: line 41 zzzz\n"
        "quoted: line 42 zzzz\n"
    )
    assert dead_letters.error_summary(error) == "an exception"


def test_a_last_frame_whose_display_overflows_the_letter_is_named_by_none() -> None:
    """The real shape behind the test above: the writer's own cut of a traceback whose last
    frame shows a source line longer than the room left, so that frame is cut away."""
    error = (
        "Traceback (most recent call last):\n"
        + "".join(
            f'  File "/app/app/core/jobs/worker.py", line {n}, in step_{n}\n    step()\n'
            for n in range(6)
        )
        + '  File "/app/app/background/handlers.py", line 88, in inner\n'
        f"    send({'x' * 2500!r})\n"
        "TimeoutError: slow\n"
    )

    stored = admin._capped(error)

    assert len(stored) <= 2000
    assert "handlers.py" not in stored
    assert dead_letters.error_summary(stored) == "an exception"
