"""One status read for a page of files (network audit 2026-12-05).

A chat page with three documents sent three ``GET /attachments/{id}/url``: each presigned a
download link the phone threw away and probed its chunks on its own.
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import get_db
from app.modules.attachments import workflow
from app.modules.attachments.schemas import STATUS_IDS_MAX, AttachmentStatusesOut
from app.tests.api_support import api_user, app_with_user
from app.tests.fakes import fake_session

_WHEN = datetime(2026, 12, 1, tzinfo=UTC)


def _row(content_type: str, *, verified: bool = True, name: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        index_coverage_json=None,
        content_type=content_type,
        verified_at=_WHEN if verified else None,
        created_at=_WHEN,
        linked_at=None,
        original_filename=name,
    )


async def test_index_statuses_reads_a_page_of_files_in_two_queries() -> None:
    indexed = _row("application/pdf", name="notes.pdf")
    reading = _row("text/plain", name="draft.txt")
    unverified = _row("application/pdf", verified=False)
    photo = _row("image/png")
    gone = uuid4()
    session = fake_session()
    user = api_user()
    rows = [photo, unverified, reading, indexed]
    with (
        patch.object(workflow.attachments_repo, "get_by_ids", AsyncMock(return_value=rows)) as read,
        patch.object(
            workflow.chunks_repo,
            "attachments_with_chunks",
            AsyncMock(return_value={indexed.id}),
        ) as chunks,
    ):
        out = await workflow.index_statuses(
            session, user, [indexed.id, reading.id, gone, unverified.id, photo.id, indexed.id]
        )
    read.assert_awaited_once()
    # Only verified documents are probed; an image is ready without one.
    chunks.assert_awaited_once_with(session, user.id, [reading.id, indexed.id])
    # In the order asked, once each; the gone file is left out.
    assert [(s.id, s.indexed) for s in out.statuses] == [
        (indexed.id, True),
        (reading.id, False),
        (unverified.id, False),
        (photo.id, True),
    ]
    assert out.statuses[0].original_filename == "notes.pdf"


@pytest.mark.parametrize(
    "linked_minutes_ago, coverage, state",
    [
        (5, None, "processing"),  # Its job may still be reading it.
        (24 * 60, None, "failed"),  # No job is left to read it: no "Reading file…" for good.
        (24 * 60, '{"state": "ready", "max_pages": 5, "max_chars": 9}', "ready"),  # A blank scan.
        (5, '{"state": "failed"}', "failed"),
    ],
)
def test_file_status_ends_processing_once_no_job_can_be_reading(
    linked_minutes_ago: int, coverage: str | None, state: str
) -> None:
    from app.models.orm import Attachment

    now = datetime(2026, 12, 22, tzinfo=UTC)
    row = Attachment(
        id=uuid4(),
        content_type="application/pdf",
        created_at=now - timedelta(days=30),  # Uploaded to Library long before.
        linked_at=now - timedelta(minutes=linked_minutes_ago),
        index_coverage_json=coverage,
    )
    assert workflow._file_status(row, False, now).state == state


def test_index_window_outlasts_every_retry_and_every_full_attempt() -> None:
    """Six attempts 15 s, 1, 4, 16 and 30 min apart (at most 20 % later each), every one run
    to a 15-minute deadline: about two and a half hours, fixed here, not re-derived."""
    with patch.object(workflow, "get_settings", return_value=Settings(job_timeout_seconds=900)):
        window = workflow._index_window().total_seconds()
    assert window >= (15 + 60 + 240 + 960 + 1800) * 1.2 + 6 * 900


def test_status_route_reads_the_ids_and_bounds_them() -> None:
    user = api_user()
    app = app_with_user(user)
    app.dependency_overrides[get_db] = lambda: fake_session()
    first, second = uuid4(), uuid4()
    answer = AttachmentStatusesOut(statuses=[])
    with patch.object(workflow, "index_statuses", AsyncMock(return_value=answer)) as statuses:
        client = TestClient(app)
        ok = client.get(f"/attachments/status?ids={first}&ids=not-a-file&ids={second}")
        too_many = client.get(
            "/attachments/status?" + "&".join(f"ids={uuid4()}" for _ in range(STATUS_IDS_MAX + 1))
        )
        none = client.get("/attachments/status")
    assert ok.status_code == 200
    assert ok.json() == {"statuses": []}
    assert statuses.await_args is not None
    # An id that is no file id names no file: the others are still read.
    assert statuses.await_args.args[2] == [first, second]
    assert too_many.status_code == 422
    assert none.status_code == 422


def test_coverage_distinguishes_partial_and_unreadable_files() -> None:
    from app.models.orm import Attachment

    row = Attachment(id=uuid4(), content_type="application/pdf", created_at=_WHEN)
    row.index_coverage_json = '{"state":"partial","pages_read":2,"total_pages":4}'
    status = workflow._file_status(row, True, _WHEN)
    assert status.state == "partial" and status.pages_read == 2 and status.total_pages == 4
    row.index_coverage_json = '{"state":"failed"}'
    assert workflow._file_status(row, False, _WHEN).state == "failed"


def test_a_document_read_whole_with_no_text_is_ready() -> None:
    from app.models.orm import Attachment

    row = Attachment(id=uuid4(), content_type="application/pdf", created_at=_WHEN)
    row.index_coverage_json = '{"state":"ready","pages_read":1,"total_pages":1}'
    status = workflow._file_status(row, False, _WHEN)
    assert status.state == "ready" and status.pages_read == status.total_pages == 1
    row.index_coverage_json = None
    assert workflow._file_status(row, False, _WHEN).state == "processing"
