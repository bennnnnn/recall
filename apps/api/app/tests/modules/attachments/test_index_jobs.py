"""A turn's documents are queued for indexing once its user message commits."""

import asyncio
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest

from app.core.config import Settings
from app.core.jobs import JobGaveUpError, JobRequest
from app.modules.attachments import jobs


def _queued(redis: object, requests: list[JobRequest]) -> list[bool]:
    """Every request queued, as ``enqueue_many`` answers."""
    return [True] * len(requests)


@pytest.fixture(autouse=True)
def recorded():
    """The outcome a file no job will read records: no database in these tests."""
    with patch.object(jobs.attachment_rag, "record_index_failed", AsyncMock()) as record:
        yield record


def _patches(enqueue: AsyncMock, *, capped: bool = False):
    return (
        patch.object(jobs.jobs, "enqueue_many", enqueue),
        patch.object(jobs, "get_redis_client", return_value=AsyncMock()),
        patch.object(jobs.quota_service, "global_spend_exceeded", AsyncMock(return_value=capped)),
    )


async def test_library_reuse_in_another_chat_gets_an_independent_index_job() -> None:
    enqueue = AsyncMock(side_effect=_queued)
    attachment_id = str(uuid4())
    first_chat, second_chat = uuid4(), uuid4()
    first, second, third = _patches(enqueue)
    with first, second, third:
        for chat_id in (first_chat, second_chat):
            queued = await jobs.enqueue_index_jobs(
                Settings(), user_id=uuid4(), chat_id=chat_id, attachment_ids=[attachment_id]
            )
            assert queued == {attachment_id}

    requests = [call.args[1][0] for call in enqueue.call_args_list]
    assert [request.job_type for request in requests] == [jobs.INDEX_JOB] * 2
    assert [request.dedupe_key for request in requests] == [
        f"attachment_index:{attachment_id}:{first_chat}",
        f"attachment_index:{attachment_id}:{second_chat}",
    ]


async def test_enqueue_index_jobs_answers_only_the_files_queued(recorded: AsyncMock) -> None:
    """One rejected XADD loses only its file: the turn waits on the others alone, and the lost
    one records "failed" at once rather than reading "processing" for hours."""
    enqueue = AsyncMock(return_value=[True, False])
    user_id, chat_id, a, b = uuid4(), uuid4(), str(uuid4()), str(uuid4())
    first, second, third = _patches(enqueue)
    with first, second, third:
        queued = await jobs.enqueue_index_jobs(
            Settings(), user_id=user_id, chat_id=chat_id, attachment_ids=[a, b]
        )

    assert queued == {a}
    # Recorded for the chat it was sent in, and only while it is linked there.
    recorded.assert_awaited_once_with(user_id, UUID(b), chat_id)


async def test_a_file_whose_enqueue_got_no_answer_records_nothing(recorded: AsyncMock) -> None:
    """A dropped connection after Redis took the XADD: the job may run, and "failed" recorded
    for it settled the phone's chip as unreadable for good. The turn waits on it too."""
    enqueue = AsyncMock(return_value=[True, None])
    a, b = str(uuid4()), str(uuid4())
    first, second, third = _patches(enqueue)
    with first, second, third:
        queued = await jobs.enqueue_index_jobs(
            Settings(), user_id=uuid4(), chat_id=uuid4(), attachment_ids=[a, b]
        )

    assert queued == {a, b}
    recorded.assert_not_awaited()


async def test_a_spend_capped_turn_records_every_file_it_queued_none_for(
    recorded: AsyncMock,
) -> None:
    user_id, chat_id, a, b = uuid4(), uuid4(), uuid4(), uuid4()
    first, second, third = _patches(AsyncMock(), capped=True)
    with first, second, third:
        queued = await jobs.enqueue_index_jobs(
            Settings(), user_id=user_id, chat_id=chat_id, attachment_ids=[str(a), str(b)]
        )

    assert queued == set()
    assert {call.args for call in recorded.await_args_list} == {
        (user_id, a, chat_id),
        (user_id, b, chat_id),
    }


@pytest.mark.parametrize(
    "settings, capped, attachment_ids",
    [
        (Settings(attachment_rag_enabled=False), False, ["a"]),
        (Settings(), True, ["a"]),  # global spend cap: background LLM work pauses
        (Settings(), False, []),
    ],
)
async def test_enqueue_index_jobs_skips(
    settings: Settings, capped: bool, attachment_ids: list[str]
) -> None:
    enqueue = AsyncMock()
    first, second, third = _patches(enqueue, capped=capped)
    with first, second, third:
        queued = await jobs.enqueue_index_jobs(
            settings, user_id=uuid4(), chat_id=uuid4(), attachment_ids=attachment_ids
        )

    enqueue.assert_not_awaited()
    assert queued == set()


async def test_enqueue_index_jobs_never_raises_into_the_turn() -> None:
    enqueue = AsyncMock(side_effect=ConnectionError("redis down"))
    first, second, third = _patches(enqueue)
    with first, second, third:
        queued = await jobs.enqueue_index_jobs(
            Settings(), user_id=uuid4(), chat_id=uuid4(), attachment_ids=["a", "b"]
        )

    assert enqueue.await_count == 1  # Both files in one round trip.
    assert queued == set()


_PAYLOAD_IDS = (uuid4(), uuid4(), uuid4())


def _payload() -> dict[str, str]:
    user_id, attachment_id, chat_id = _PAYLOAD_IDS
    return {"user_id": str(user_id), "attachment_id": str(attachment_id), "chat_id": str(chat_id)}


@pytest.mark.asyncio
@pytest.mark.parametrize("last", [True, False])
async def test_a_failed_index_records_failed_only_on_its_last_attempt(last: bool) -> None:
    """Retries follow any other failure: the file is still "processing" until the last."""
    with (
        patch.object(
            jobs.attachment_rag,
            "index_attachment",
            AsyncMock(side_effect=jobs.attachment_rag.AttachmentIndexError("R2 down")),
        ),
        patch.object(jobs.attachment_rag, "record_index_failed", AsyncMock()) as record,
        patch.object(jobs.jobs, "is_last_attempt", return_value=last),
        pytest.raises(jobs.attachment_rag.AttachmentIndexError),
    ):
        await jobs.index_attachment_job(Settings(attachment_rag_enabled=True), _payload())
    if last:
        record.assert_awaited_once_with(*_PAYLOAD_IDS)
    else:
        record.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_index_past_its_own_deadline_records_failed_and_gives_up() -> None:
    """The worker dead-letters a run past its deadline at once: the job's own, a little
    shorter, lets the file say so first. Given up, not refused: the hourly pass replays it."""

    async def _hangs(*_args: object, **_kwargs: object) -> int:
        await asyncio.sleep(60)
        return 0

    with (
        patch.object(jobs.attachment_rag, "index_attachment", _hangs),
        patch.object(jobs.attachment_rag, "record_index_failed", AsyncMock()) as record,
        pytest.raises(JobGaveUpError),
    ):
        # A 30 ms worker deadline: the job's own ends at half of it.
        settings = Settings(attachment_rag_enabled=True, job_timeout_seconds=0.03)
        await jobs.index_attachment_job(settings, _payload())
    record.assert_awaited_once_with(*_PAYLOAD_IDS)


@pytest.mark.asyncio
async def test_a_failure_recording_the_outcome_never_hides_the_job_error() -> None:
    with (
        patch.object(
            jobs.attachment_rag,
            "index_attachment",
            AsyncMock(side_effect=jobs.attachment_rag.AttachmentIndexError("R2 down")),
        ),
        patch.object(
            jobs.attachment_rag, "record_index_failed", AsyncMock(side_effect=OSError("db"))
        ),
        patch.object(jobs.jobs, "is_last_attempt", return_value=True),
        pytest.raises(jobs.attachment_rag.AttachmentIndexError),
    ):
        await jobs.index_attachment_job(Settings(attachment_rag_enabled=True), _payload())


def test_the_jobs_own_deadline_ends_before_the_workers() -> None:
    assert jobs._own_deadline(Settings(job_timeout_seconds=900)) == 885
    assert jobs._own_deadline(Settings(job_timeout_seconds=10)) == 5
    assert jobs._own_deadline(Settings(job_timeout_seconds=0)) is None


@pytest.mark.asyncio
async def test_a_run_skipped_after_it_was_queued_records_its_file() -> None:
    with patch.object(jobs.attachment_rag, "record_index_failed", AsyncMock()) as record:
        await jobs.record_not_run(_payload())
        await jobs.record_not_run({"user_id": "not-a-uuid"})
    record.assert_awaited_once_with(*_PAYLOAD_IDS)
