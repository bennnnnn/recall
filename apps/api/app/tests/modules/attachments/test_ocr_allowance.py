"""Scanned-PDF OCR in the index job takes one of the owner's daily scanned-document slots
(Pro 100 a day); Free's is covered by the message the PDF was sent with."""

from contextlib import asynccontextmanager, contextmanager
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.attachments import ocr_allowance
from app.modules.attachments.content import ExtractedText
from app.modules.attachments.rag import index_attachment
from app.services.quota import counters

_PDF = "application/pdf"


def _user(plan: str = "pro") -> MagicMock:
    user = MagicMock()
    user.id = uuid4()
    user.plan = plan
    return user


@asynccontextmanager
async def _session(*_args, **_kwargs):
    yield MagicMock(execute=AsyncMock(), commit=AsyncMock())


@contextmanager
def _owner(fake_redis, user):
    with (
        patch.object(ocr_allowance, "SessionLocal", _session),
        patch.object(ocr_allowance.users_repo, "get_by_id", AsyncMock(return_value=user)),
        patch.object(ocr_allowance, "get_redis_client", return_value=fake_redis),
    ):
        yield


async def _slots_used(fake_redis, user) -> int:
    key = counters.daily_key(counters.COUNTERS["document_ocr"].prefix, user.id)
    return int(await fake_redis.get(key) or 0)


@pytest.mark.parametrize(
    "content_type, ocr_enabled, used, plan, reserved",
    [
        (_PDF, True, 0, "pro", True),
        (_PDF, True, 99, "pro", True),  # the last of a hundred
        (_PDF, True, 100, "pro", False),  # at the cap: no OCR today
        (_PDF, False, 0, "pro", False),  # OCR switched off
        ("text/plain", True, 0, "pro", False),  # nothing to OCR
    ],
)
async def test_reserve_ocr_takes_a_scanned_document_slot_for_a_pdf(
    fake_redis, content_type: str, ocr_enabled: bool, used: int, plan: str, reserved: bool
) -> None:
    user = _user(plan)
    settings = Settings(attachment_ocr_enabled=ocr_enabled)
    for _ in range(used):
        assert await counters.reserve("document_ocr", fake_redis, user, settings)

    with _owner(fake_redis, user):
        day = await ocr_allowance.reserve_ocr(settings, user.id, content_type, uuid4())

    assert (day is not None) is reserved
    assert await _slots_used(fake_redis, user) == used + int(reserved)


async def test_pro_resending_scanned_pdfs_stops_at_a_hundred(fake_redis) -> None:
    """A resend from the Library makes a new copy that skips the presign's document count,
    and the index job reads each copy again: every copy takes its own slot, so a Pro user
    resending the same ten scanned PDFs on every message stops at 100 OCR'd a day."""
    user = _user("pro")
    settings = Settings(attachment_ocr_enabled=True)
    with _owner(fake_redis, user):
        days = [
            await ocr_allowance.reserve_ocr(settings, user.id, _PDF, uuid4()) for _ in range(110)
        ]

    assert sum(day is not None for day in days) == 100
    assert days[99] is not None and days[100] is None
    assert await _slots_used(fake_redis, user) == 100


async def test_free_ocr_is_covered_by_its_message_and_its_refund_lowers_nothing(
    fake_redis,
) -> None:
    """Free's scanned documents follow its messages: no slot is taken, so the refund of a
    reserved file gives nothing back, even to a counter another plan's day raised."""
    user = _user("free")
    settings = Settings(attachment_ocr_enabled=True)
    key = counters.daily_key(counters.COUNTERS["document_ocr"].prefix, user.id)
    await fake_redis.set(key, 7, ex=600)  # counted earlier today, on Pro
    first = uuid4()
    with _owner(fake_redis, user):
        days = [await ocr_allowance.reserve_ocr(settings, user.id, _PDF, first)]
        days += [
            await ocr_allowance.reserve_ocr(settings, user.id, _PDF, uuid4()) for _ in range(40)
        ]
        await ocr_allowance.refund_ocr(user.id, first, days[0])

    assert all(day is not None for day in days)
    assert await fake_redis.get(key) == "7"


async def test_reserve_ocr_skips_a_deleted_owner(fake_redis) -> None:
    with _owner(fake_redis, None):
        assert await ocr_allowance.reserve_ocr(Settings(), uuid4(), _PDF, uuid4()) is None


@pytest.mark.parametrize(
    "details, refunded",
    [
        (ExtractedText(text="typed pages"), True),
        (ExtractedText(text="partial", unread_pages=(2,), render_failed=True), True),
        (ExtractedText(text="partial", unread_pages=(2,)), True),  # text layer: no vision call ran
        (ExtractedText(text="scanned pages", via_ocr=True), False),
        (None, True),  # nothing rendered or read: no vision call ran
    ],
)
async def test_release_unused_ocr_refunds_only_a_text_layer_pdf(
    fake_redis, details: ExtractedText | None, refunded: bool
) -> None:
    user = _user()
    attachment_id = uuid4()
    with _owner(fake_redis, user):
        day = await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, attachment_id)
        await ocr_allowance.release_unused_ocr(user.id, attachment_id, day, details)

    assert await _slots_used(fake_redis, user) == int(not refunded)


@pytest.mark.parametrize("slot, allow_ocr", [(True, True), (False, False)])
async def test_index_attachment_ocrs_a_pdf_only_with_a_slot(slot: bool, allow_ocr: bool) -> None:
    from datetime import date

    row = MagicMock()
    row.id = uuid4()
    row.user_id = uuid4()
    row.storage_key = "user/scan"
    row.content_type = _PDF
    extract = AsyncMock(return_value=None)
    release = AsyncMock()

    with (
        patch("app.modules.attachments.rag.SessionLocal", _session),
        patch(
            "app.modules.attachments.rag.attachments_repo.get_by_id",
            AsyncMock(return_value=row),
        ),
        patch(
            "app.modules.attachments.rag.attachment_content_service.read_attachment_bytes",
            AsyncMock(return_value=b"%PDF"),
        ),
        patch(
            "app.modules.attachments.rag.attachment_content_service.extract_text_details_async",
            extract,
        ),
        patch.object(
            ocr_allowance,
            "reserve_ocr",
            AsyncMock(return_value=date(2026, 10, 16) if slot else None),
        ),
        patch.object(ocr_allowance, "release_unused_ocr", release),
        patch.object(ocr_allowance, "recall_ocr_text", AsyncMock(return_value=None)),
    ):
        count = await index_attachment(
            Settings(attachment_rag_enabled=True),
            user_id=row.user_id,
            attachment_id=row.id,
        )

    assert count == 0
    assert extract.await_args is not None
    assert extract.await_args.kwargs["allow_ocr"] is allow_ocr
    release.assert_awaited_once()


async def test_reserve_ocr_charges_one_slot_per_file_across_retries(fake_redis) -> None:
    user = _user()
    attachment_id = uuid4()
    with _owner(fake_redis, user):
        counted = Settings()
        first = await ocr_allowance.reserve_ocr(counted, user.id, _PDF, attachment_id)
        retry = await ocr_allowance.reserve_ocr(counted, user.id, _PDF, attachment_id)
        other = await ocr_allowance.reserve_ocr(counted, user.id, _PDF, uuid4())

    assert first is not None and retry == first and other is not None
    assert await _slots_used(fake_redis, user) == 2


async def test_refund_ocr_gives_the_slot_back_once(fake_redis) -> None:
    user = _user()
    attachment_id = uuid4()
    with _owner(fake_redis, user):
        day = await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, attachment_id)
        await ocr_allowance.refund_ocr(user.id, attachment_id, day)
        await ocr_allowance.refund_ocr(user.id, attachment_id, day)
        assert await _slots_used(fake_redis, user) == 0
        # The next run of the same file pays again: its slot was returned.
        assert await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, attachment_id)

    assert await _slots_used(fake_redis, user) == 1


@pytest.mark.parametrize(
    "details, kept",
    [
        (ExtractedText(text="scanned pages", page_capped=True, via_ocr=True), True),
        (ExtractedText(text="typed pages"), True),
        (ExtractedText(text="partial", unread_pages=(2,), render_failed=True), True),
        (ExtractedText(text="partial", unread_pages=(2,)), False),
        (ExtractedText(text="excerpt", char_capped=True), False),
        (ExtractedText(text="", via_ocr=True), False),  # Nothing read.
        # A blank scan, every page read: its coverage write may fail and be retried.
        (ExtractedText(text="", via_ocr=True, pages_read=3, total_pages=3), True),
    ],
)
async def test_ocr_text_is_kept_for_a_retry(fake_redis, details: ExtractedText, kept: bool) -> None:
    attachment_id = uuid4()
    with patch.object(ocr_allowance, "get_redis_client", return_value=fake_redis):
        await ocr_allowance.remember_ocr_text(attachment_id, details)
        recalled = await ocr_allowance.recall_ocr_text(attachment_id)

    if kept:
        ttl = await fake_redis.ttl(ocr_allowance._text_key(attachment_id))
        if details.via_ocr or details.render_failed:
            assert ttl > ocr_allowance.jobs.attempts_span_s(
                ocr_allowance.get_settings().job_timeout_seconds
            )
        else:
            assert 0 < ttl <= 300
    assert (recalled == details) is kept
    assert (recalled is not None) is kept


async def test_unreadable_kept_ocr_text_is_ignored(fake_redis) -> None:
    attachment_id = uuid4()
    await fake_redis.set(ocr_allowance._text_key(attachment_id), "not base64 zlib")
    with patch.object(ocr_allowance, "get_redis_client", return_value=fake_redis):
        assert await ocr_allowance.recall_ocr_text(attachment_id) is None


def _index_patches(row: MagicMock, extract: AsyncMock, recalled: ExtractedText | None):
    return (
        patch("app.modules.attachments.rag.SessionLocal", _session),
        patch(
            "app.modules.attachments.rag.attachments_repo.get_by_id",
            AsyncMock(return_value=row),
        ),
        patch(
            "app.modules.attachments.rag.attachment_content_service.read_attachment_bytes",
            AsyncMock(return_value=b"%PDF"),
        ),
        patch(
            "app.modules.attachments.rag.attachment_content_service.extract_text_details_async",
            extract,
        ),
        patch.object(ocr_allowance, "recall_ocr_text", AsyncMock(return_value=recalled)),
    )


def _pdf_row() -> MagicMock:
    row = MagicMock()
    row.id = uuid4()
    row.user_id = uuid4()
    row.storage_key = "user/scan"
    row.content_type = _PDF
    return row


@pytest.mark.parametrize("write_fails", [False, True])
@pytest.mark.parametrize("refund_fails", [False, True])
async def test_index_attachment_refunds_the_slot_when_the_parse_times_out(
    write_fails: bool,
    refund_fails: bool,
) -> None:
    from datetime import date

    from app.modules.attachments import rag
    from app.modules.attachments.content import ExtractTimeoutError
    from app.modules.attachments.rag import AttachmentUnreadableError

    row = _pdf_row()
    day = date(2026, 10, 16)
    refund = AsyncMock(side_effect=OSError("Redis") if refund_fails else None)
    extract = AsyncMock(side_effect=ExtractTimeoutError(_PDF))
    first, second, third, fourth, fifth = _index_patches(row, extract, None)
    with (
        first,
        second,
        third,
        fourth,
        fifth,
        patch.object(ocr_allowance, "reserve_ocr", AsyncMock(return_value=day)),
        patch.object(ocr_allowance, "refund_ocr", refund),
        patch.object(
            rag.attachments_repo,
            "set_index_coverage",
            AsyncMock(side_effect=OSError("DB") if write_fails else None),
        ),
        # Not retried: the same file would run past its budget the same way.
        pytest.raises(AttachmentUnreadableError),
    ):
        await index_attachment(
            Settings(attachment_rag_enabled=True), user_id=row.user_id, attachment_id=row.id
        )

    assert extract.await_args is not None
    assert extract.await_args.kwargs["raise_on_timeout"] is True
    refund.assert_awaited_once_with(row.user_id, row.id, day)


async def test_index_attachment_reuses_kept_ocr_text_without_reading_again() -> None:
    row = _pdf_row()
    extract = AsyncMock()
    reserve = AsyncMock()
    first, second, third, fourth, fifth = _index_patches(
        row, extract, ExtractedText(text="", via_ocr=True)
    )
    with (
        first,
        second,
        third,
        fourth,
        fifth,
        patch.object(ocr_allowance, "reserve_ocr", reserve),
    ):
        count = await index_attachment(
            Settings(attachment_rag_enabled=True), user_id=row.user_id, attachment_id=row.id
        )

    assert count == 0
    extract.assert_not_awaited()
    reserve.assert_not_awaited()


async def test_a_busy_document_pool_is_retried_not_dead_lettered() -> None:
    from datetime import date

    from app.core.sympy_executor import WorkerBusyError
    from app.modules.attachments.rag import AttachmentIndexError

    row = _pdf_row()
    refund = AsyncMock()
    extract = AsyncMock(side_effect=WorkerBusyError("no document worker free"))
    first, second, third, fourth, fifth = _index_patches(row, extract, None)
    with (
        first,
        second,
        third,
        fourth,
        fifth,
        patch.object(ocr_allowance, "reserve_ocr", AsyncMock(return_value=date(2026, 10, 16))),
        patch.object(ocr_allowance, "refund_ocr", refund),
        pytest.raises(AttachmentIndexError),
    ):
        await index_attachment(
            Settings(attachment_rag_enabled=True), user_id=row.user_id, attachment_id=row.id
        )
    refund.assert_awaited_once()


async def test_the_index_job_dead_letters_a_file_it_cannot_read_in_time() -> None:
    from app.core.jobs import JobDiscardError
    from app.modules.attachments import jobs as attachment_jobs
    from app.modules.attachments.rag import AttachmentUnreadableError

    payload = {"attachment_id": str(uuid4()), "user_id": str(uuid4())}
    with (
        patch.object(
            attachment_jobs.attachment_rag,
            "index_attachment",
            AsyncMock(side_effect=AttachmentUnreadableError("could not read in time")),
        ),
        pytest.raises(JobDiscardError),
    ):
        await attachment_jobs.index_attachment_job(Settings(attachment_rag_enabled=True), payload)


async def test_indexing_reads_and_parses_nothing_again_after_the_turns_inline_parse(
    fake_redis,
) -> None:
    """The turn's inline parse of a typed file hands its text to indexing through Redis:
    indexing then neither downloads the file again nor parses it again."""
    from app.modules.attachments.content import format_attachment_lines

    settings = Settings(attachment_rag_enabled=True, mock_llm_enabled=True)
    row = MagicMock()
    row.id, row.user_id = uuid4(), uuid4()
    row.storage_key, row.content_type = "user/notes", "text/plain"
    with patch.object(ocr_allowance, "get_redis_client", return_value=fake_redis):
        lines, _image = await format_attachment_lines(
            MagicMock(),
            attachment_id=str(row.id),
            content_type="text/plain",
            storage_key=row.storage_key,
            size_bytes=40,
            settings=settings,
            data=b"Photosynthesis turns light into sugar.",
            pending_scans=[],
        )
        assert any("Photosynthesis" in line for line in lines)

        read = AsyncMock()
        parse = AsyncMock()
        replace = AsyncMock(return_value=True)
        with (
            patch("app.modules.attachments.rag.SessionLocal", _session),
            patch(
                "app.modules.attachments.rag.attachments_repo.get_by_id",
                AsyncMock(return_value=row),
            ),
            patch(
                "app.modules.attachments.rag.attachment_content_service.read_attachment_bytes",
                read,
            ),
            patch(
                "app.modules.attachments.rag.attachment_content_service.extract_text_details_async",
                parse,
            ),
            patch(
                "app.modules.attachments.rag.embedding_gateway.embed_many",
                AsyncMock(return_value=[[0.1] * 8]),
            ),
            patch("app.modules.attachments.rag.chunks_repo.replace_chunks", replace),
            patch("app.modules.attachments.rag.attachments_repo.set_index_coverage", AsyncMock()),
        ):
            count = await index_attachment(settings, user_id=row.user_id, attachment_id=row.id)

    assert count == 1
    read.assert_not_awaited()
    parse.assert_not_awaited()
    assert replace.await_args is not None
    assert "Photosynthesis" in replace.await_args.kwargs["chunks"][0][1]


@pytest.mark.parametrize("last", [False, True])
async def test_an_ocr_outage_retries_and_its_last_try_keeps_the_text_layer(last: bool) -> None:
    """A mixed PDF whose scanned pages all failed: retried with its slot given back, and on the
    last try its typed pages are indexed rather than none (review of #3191)."""
    from datetime import date

    from app.modules.attachments import rag
    from app.modules.attachments.ocr import OcrUnavailableError

    row = _pdf_row()
    layer = ExtractedText(text="typed pages", unread_pages=(2,), total_pages=2, pages_read=1)
    extract = AsyncMock(side_effect=OcrUnavailableError("none back", layer))
    refund = AsyncMock()
    _session_patch, _get, read_bytes, extract_patch, _recall = _index_patches(row, extract, None)
    with (
        read_bytes,
        extract_patch,
        patch.object(rag, "get_storage_gateway", MagicMock()),
        patch.object(ocr_allowance, "reserve_ocr", AsyncMock(return_value=date(2026, 10, 16))),
        patch.object(ocr_allowance, "refund_ocr", refund),
        patch.object(rag.jobs, "is_last_attempt", return_value=last),
    ):
        if last:
            details = await rag._extract_for_index(
                Settings(), row.id, row.user_id, row.storage_key, _PDF
            )
            assert details is layer
        else:
            with pytest.raises(rag.AttachmentIndexError):
                await rag._extract_for_index(Settings(), row.id, row.user_id, row.storage_key, _PDF)
    refund.assert_awaited()


@pytest.mark.parametrize("other_spent", [False, True])
async def test_cancelling_an_index_while_another_uses_its_slot(fake_redis, other_spent):
    import asyncio

    from app.modules.attachments import content, rag

    user, file = _user(), uuid4()
    settings = Settings(attachment_ocr_enabled=True)
    started = asyncio.Event()

    async def parse(*args, **kwargs):
        started.set()
        await asyncio.Future()

    with (
        _owner(fake_redis, user),
        patch.object(rag, "get_storage_gateway"),
        patch.object(content, "read_attachment_bytes", AsyncMock(return_value=b"%PDF")),
        patch.object(content, "run_document", parse),
    ):
        job = asyncio.create_task(rag._extract_for_index(settings, file, user.id, "key", _PDF))
        try:
            await asyncio.wait_for(started.wait(), 5)
            day = await ocr_allowance.reserve_ocr(settings, user.id, _PDF, file)
            assert day is not None
        finally:
            job.cancel()
            with pytest.raises(asyncio.CancelledError):
                await job
        assert await _slots_used(fake_redis, user) == 1
        if not other_spent:
            await ocr_allowance.refund_ocr(user.id, file, day)
            assert await _slots_used(fake_redis, user) == 0


async def test_concurrent_unused_shares_return_exactly_one_slot(fake_redis):
    import asyncio

    user, file = _user(), uuid4()
    with _owner(fake_redis, user):
        day = await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, file)
        assert day is not None
        # Keep an unrelated charge so that a second refund cannot hide at zero.
        await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, uuid4())
        await asyncio.gather(
            *(ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, file) for _ in range(2))
        )
        assert await _slots_used(fake_redis, user) == 2
        await asyncio.gather(*(ocr_allowance.refund_ocr(user.id, file, day) for _ in range(3)))
        assert await _slots_used(fake_redis, user) == 1


async def test_last_share_refund_survives_a_lost_transaction_reply(fake_redis):
    """EXEC succeeded but the connection dropped before the worker got the result."""
    user, file = _user(), uuid4()
    with _owner(fake_redis, user):
        day = await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, file)
        assert day is not None
        await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, uuid4())
        pipe = fake_redis.pipeline(transaction=True)
        execute = pipe.execute

        async def lose_reply():
            await execute()
            raise ConnectionError("lost Redis reply")

        with (
            patch.object(fake_redis, "pipeline", return_value=pipe),
            patch.object(pipe, "execute", lose_reply),
        ):
            await ocr_allowance.refund_ocr(user.id, file, day)
        await ocr_allowance.refund_ocr(user.id, file, day)
        assert await _slots_used(fake_redis, user) == 1
        key = counters.daily_key(counters.COUNTERS["document_ocr"].prefix, user.id, day)
        assert await fake_redis.ttl(key) > 0


@pytest.mark.parametrize("committed", [True, False])
@pytest.mark.parametrize("joining", [True, False])
async def test_shared_slot_recovers_ambiguous_transaction(fake_redis, committed, joining):
    """A dropped connection on either side of EXEC must leave exactly one share per job."""
    from redis.exceptions import ConnectionError as RedisConnectionError

    user, file = _user(), uuid4()
    settings = Settings()
    with _owner(fake_redis, user):
        day = await ocr_allowance.reserve_ocr(settings, user.id, _PDF, file)
        assert day is not None
        if not joining:
            assert await ocr_allowance.reserve_ocr(settings, user.id, _PDF, file) == day

        pipe = fake_redis.pipeline(transaction=True)
        execute = pipe.execute
        dropped = False

        async def disconnect_once():
            nonlocal dropped
            if dropped:
                return await execute()
            dropped = True
            if committed:
                await execute()
            raise RedisConnectionError("lost EXEC reply")

        with (
            patch.object(fake_redis, "pipeline", return_value=pipe),
            patch.object(pipe, "execute", disconnect_once),
        ):
            if joining:
                assert await ocr_allowance.reserve_ocr(settings, user.id, _PDF, file) == day
            else:
                await ocr_allowance.refund_ocr(user.id, file, day)
        assert dropped
        if joining:
            await ocr_allowance.refund_ocr(user.id, file, day)
        assert await _slots_used(fake_redis, user) == 1
        await ocr_allowance.refund_ocr(user.id, file, day)
        assert await _slots_used(fake_redis, user) == 0


@pytest.mark.parametrize("committed", [False, True])
async def test_first_slot_survives_an_ambiguous_charge(fake_redis, committed):
    """Before or after the first EXEC, an unused reservation must refund exactly one slot."""
    from redis.exceptions import ConnectionError as RedisConnectionError

    user, file = _user(), uuid4()
    with _owner(fake_redis, user):
        await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, uuid4())
        pipe = fake_redis.pipeline(transaction=True)
        execute = pipe.execute
        lost = False

        async def disconnect_once():
            nonlocal lost
            if lost:
                return await execute()
            lost = True
            if committed:
                await execute()
            raise RedisConnectionError("first reservation lost its reply")

        with (
            patch.object(fake_redis, "pipeline", return_value=pipe),
            patch.object(pipe, "execute", disconnect_once),
        ):
            day = await ocr_allowance.reserve_ocr(Settings(), user.id, _PDF, file)
        assert lost and day is not None
        assert await _slots_used(fake_redis, user) == 2
        await ocr_allowance.refund_ocr(user.id, file, day)
        assert await _slots_used(fake_redis, user) == 1


@pytest.mark.parametrize("committed", [False, True])
@pytest.mark.parametrize("joining", [False, True])
@pytest.mark.parametrize("refunding", [False, True])
async def test_cancelled_slot_change_leaves_only_the_other_jobs_share(
    fake_redis, committed, joining, refunding
):
    import asyncio

    user, file = _user(), uuid4()
    settings = Settings()
    with _owner(fake_redis, user):
        if joining:
            original = await ocr_allowance.reserve_ocr(settings, user.id, _PDF, file)
        if refunding:
            day = await ocr_allowance.reserve_ocr(settings, user.id, _PDF, file)
        pipe = fake_redis.pipeline(transaction=True)
        execute = pipe.execute
        cancelled = False

        async def cancel_once():
            nonlocal cancelled
            if cancelled:
                return await execute()
            cancelled = True
            if committed:
                await execute()
            raise asyncio.CancelledError

        with (
            patch.object(fake_redis, "pipeline", return_value=pipe),
            patch.object(pipe, "execute", cancel_once),
            pytest.raises(asyncio.CancelledError),
        ):
            if refunding:
                await ocr_allowance.release_unused_ocr(user.id, file, day, None)
            else:
                await ocr_allowance.reserve_ocr(settings, user.id, _PDF, file)
        assert cancelled
        assert await _slots_used(fake_redis, user) == int(joining)
        # The reclaimed job reads only the text layer and gives its share back.
        retry = await ocr_allowance.reserve_ocr(settings, user.id, _PDF, file)
        await ocr_allowance.refund_ocr(user.id, file, retry)
        assert await _slots_used(fake_redis, user) == int(joining)
        if joining:
            await ocr_allowance.refund_ocr(user.id, file, original)
            assert await _slots_used(fake_redis, user) == 0


async def _commit_partial_last(redis, row_id, complete, partial):
    """Hold the first transaction after its read until a second writer has committed."""
    import asyncio

    ready = asyncio.Event()
    resume = asyncio.Event()
    pipeline = redis.pipeline
    first = pipeline(transaction=True)
    execute = first.execute

    async def delayed_commit():
        ready.set()
        await resume.wait()
        return await execute()

    def next_pipeline(*args, **kwargs):
        return pipeline(*args, **kwargs) if ready.is_set() else first

    with (
        patch.object(redis, "pipeline", side_effect=next_pipeline),
        patch.object(first, "execute", delayed_commit),
    ):
        job = asyncio.create_task(ocr_allowance.remember_ocr_text(row_id, partial))
        try:
            await asyncio.wait_for(ready.wait(), 3)
            await ocr_allowance.remember_ocr_text(row_id, complete)
            assert await ocr_allowance.recall_ocr_text(row_id) == complete
        finally:
            resume.set()
            await job


@pytest.mark.parametrize("order", ["partial_first", "complete_first", "overlap"])
async def test_relinked_file_retry_keeps_complete_ocr_despite_a_late_partial_result(order):
    from app.modules.attachments import rag

    row = _pdf_row()
    complete = ExtractedText(
        text="[page 1] Introduction\n\n[page 2] Conservation of energy",
        total_pages=2,
        pages_read=2,
        via_ocr=True,
    )
    partial = ExtractedText(
        text="[page 1] Introduction",
        total_pages=2,
        pages_read=1,
        via_ocr=True,
        unread_pages=(2,),
    )
    if order == "overlap":
        await _commit_partial_last(ocr_allowance.get_redis_client(), row.id, complete, partial)
    else:
        for result in (complete, partial) if order == "complete_first" else (partial, complete):
            await ocr_allowance.remember_ocr_text(row.id, result)
    replace = AsyncMock(return_value=True)
    with (
        patch.object(rag, "SessionLocal", _session),
        patch.object(rag.attachments_repo, "get_by_id", AsyncMock(return_value=row)),
        patch.object(rag.attachment_content_service, "read_attachment_bytes", AsyncMock()) as read,
        patch.object(rag.embedding_gateway, "embed_many", AsyncMock(return_value=[[0.1] * 8])),
        patch.object(rag.chunks_repo, "replace_chunks", replace),
        patch.object(rag.attachments_repo, "set_index_coverage", AsyncMock()),
    ):
        assert (
            await index_attachment(
                Settings(attachment_rag_enabled=True), user_id=row.user_id, attachment_id=row.id
            )
            == 1
        )
    read.assert_not_awaited()
    assert "Conservation of energy" in replace.await_args.kwargs["chunks"][0][1]
