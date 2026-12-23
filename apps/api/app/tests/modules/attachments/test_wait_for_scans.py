"""A turn with a scan still being read waits a little for its index job, no longer than needed."""

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID, uuid4

import pytest

from app.modules.attachments import rag
from app.tests.fakes import fake_session


@asynccontextmanager
async def _session(*_args, **_kwargs):
    yield fake_session()


def _row(attachment_id: UUID, coverage: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=attachment_id, index_coverage_json=json.dumps(coverage) if coverage else None
    )


def _patches(chunks: AsyncMock, rows: AsyncMock):
    """No real waiting: the checks run back to back."""
    return (
        patch.object(rag, "SessionLocal", _session),
        patch.object(rag.chunks_repo, "attachments_with_chunks", chunks),
        patch.object(rag.attachments_repo, "get_by_ids", rows),
        patch.object(rag, "SCAN_CHECK_WAITS", (0, 0, 0, 0)),
    )


async def test_wait_for_scans_ends_once_every_file_has_chunks() -> None:
    first, second = uuid4(), uuid4()
    chunks = AsyncMock(side_effect=[{first}, {first, second}])
    rows = AsyncMock(return_value=[_row(second)])
    a, b, c, d = _patches(chunks, rows)
    with a, b, c, d:
        await rag.wait_for_scans(uuid4(), [first, second])

    assert chunks.await_count == 2


@pytest.mark.parametrize(
    "coverage",
    [
        # No OCR slot left: the run recorded the file unreadable in about a second.
        {"state": "failed", "pages_read": 0, "total_pages": 3},
        # A blank scan: read whole, nothing to search.
        {"state": "ready", "pages_read": 2, "total_pages": 2, "max_pages": 5, "max_chars": 9},
    ],
)
async def test_wait_for_scans_ends_on_an_outcome_with_nothing_to_search(coverage: dict) -> None:
    scan = uuid4()
    chunks = AsyncMock(return_value=set())
    rows = AsyncMock(return_value=[_row(scan, coverage)])
    a, b, c, d = _patches(chunks, rows)
    with a, b, c, d:
        await rag.wait_for_scans(uuid4(), [scan])

    assert chunks.await_count == 1


async def test_wait_for_scans_gives_up_quietly_after_its_last_check() -> None:
    scan = uuid4()
    chunks = AsyncMock(return_value=set())
    rows = AsyncMock(return_value=[_row(scan)])
    a, b, c, d = _patches(chunks, rows)
    with a, b, c, d:
        await rag.wait_for_scans(uuid4(), [scan])

    assert chunks.await_count == len(rag.SCAN_CHECK_WAITS)


def test_scan_checks_wait_about_six_seconds_in_all() -> None:
    """Inside the six-second bound, so the last check is never cut off."""
    assert rag.SCAN_CHECK_WAITS[0] <= 0.5
    assert sum(rag.SCAN_CHECK_WAITS) < 6


async def test_scan_deadline_cancels_a_stalled_read_and_returns_to_the_turn() -> None:
    loop = asyncio.get_running_loop()
    read = loop.create_future()
    deadline = asyncio.timeout(None)
    timeout = Mock(return_value=deadline)
    clock = SimpleNamespace(sleep=asyncio.sleep, timeout=timeout)

    async def stalled(*_args):
        # Expire the real timeout only once the query is pending, without a six-second sleep.
        deadline.reschedule(loop.time())
        return await read

    chunks = AsyncMock(side_effect=stalled)
    a, b, c, d = _patches(chunks, AsyncMock())
    async with asyncio.timeout(2):  # guard the test itself if the read is left pending
        with a, b, c, d, patch.object(rag, "asyncio", clock):
            await rag.wait_for_scans(uuid4(), [uuid4()])

    timeout.assert_called_once_with(6)
    chunks.assert_awaited_once()
    assert deadline.expired() and read.cancelled()


async def test_wait_for_scans_never_raises_into_the_turn() -> None:
    chunks = AsyncMock(side_effect=ConnectionError("db down"))
    a, b, c, d = _patches(chunks, AsyncMock())
    with a, b, c, d:
        await rag.wait_for_scans(uuid4(), [uuid4()])


@pytest.mark.parametrize(
    "raw, state",
    [
        (None, None),
        ("", None),
        ("not json", None),
        ('["ready"]', None),
        ('{"max_pages": 5}', None),
        ('{"state": "processing"}', None),
        ('{"state": "partial"}', "partial"),
        ('{"state": "failed"}', "failed"),
    ],
)
def test_recorded_index_state(raw: str | None, state: str | None) -> None:
    assert rag.recorded_index_state(raw) == state
