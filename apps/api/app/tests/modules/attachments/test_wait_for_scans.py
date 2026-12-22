"""A turn with a scan still being read waits a little for its index job, no longer than needed."""

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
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


def _patches(chunks: AsyncMock, rows: AsyncMock, sleep: AsyncMock):
    return (
        patch.object(rag, "SessionLocal", _session),
        patch.object(rag.chunks_repo, "attachments_with_chunks", chunks),
        patch.object(rag.attachments_repo, "get_by_ids", rows),
        patch.object(rag.asyncio, "sleep", sleep),
    )


async def test_wait_for_scans_ends_once_every_file_has_chunks() -> None:
    first, second = uuid4(), uuid4()
    chunks = AsyncMock(side_effect=[{first}, {first, second}])
    rows = AsyncMock(return_value=[_row(second)])
    sleep = AsyncMock()
    a, b, c, d = _patches(chunks, rows, sleep)
    with a, b, c, d:
        await rag.wait_for_scans(uuid4(), [first, second])

    assert chunks.await_count == 2
    assert sleep.await_count == 2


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
    sleep = AsyncMock()
    a, b, c, d = _patches(chunks, rows, sleep)
    with a, b, c, d:
        await rag.wait_for_scans(uuid4(), [scan])

    assert sleep.await_count == 1


async def test_wait_for_scans_gives_up_quietly_after_its_last_check() -> None:
    scan = uuid4()
    chunks = AsyncMock(return_value=set())
    rows = AsyncMock(return_value=[_row(scan)])
    sleep = AsyncMock()
    a, b, c, d = _patches(chunks, rows, sleep)
    with a, b, c, d:
        await rag.wait_for_scans(uuid4(), [scan])

    assert [call.args[0] for call in sleep.await_args_list] == [0.5, 1, 1.5, 2.5]
    assert chunks.await_count == 4


async def test_wait_for_scans_never_raises_into_the_turn() -> None:
    chunks = AsyncMock(side_effect=ConnectionError("db down"))
    a, b, c, d = _patches(chunks, AsyncMock(), AsyncMock())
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
