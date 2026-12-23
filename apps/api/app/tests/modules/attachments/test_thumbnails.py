"""Thumbnails round up to a few stored sizes, are made once, and go with their object."""

import asyncio
import io
from unittest.mock import AsyncMock, MagicMock

import pytest
from PIL import Image

from app.core.config import Settings
from app.modules.attachments import lifecycle, thumbnails


def _png(side: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (side, side), (200, 30, 30)).save(buf, format="PNG")
    return buf.getvalue()


class _Store:
    def __init__(self, objects: dict[str, bytes]) -> None:
        self.objects = dict(objects)
        self.reads: list[str] = []

    async def read_bytes(self, key: str) -> bytes | None:
        self.reads.append(key)
        return self.objects.get(key)

    async def object_size(self, key: str) -> int | None:
        return len(self.objects[key]) if key in self.objects else None

    async def delete_bytes(self, key: str) -> None:
        self.objects.pop(key, None)

    async def write_bytes(self, key: str, data: bytes, *, on_late_write=None) -> None:
        self.objects[key] = data


@pytest.mark.parametrize(
    "width, edge",
    [(None, None), (0, None), (-5, None), (1, 64), (64, 64), (65, 128), (300, 384), (9000, 512)],
)
def test_thumbnail_edge_rounds_up_to_a_stored_size(width: int | None, edge: int | None) -> None:
    assert thumbnails.thumbnail_edge(width) == edge


def test_thumbnails_live_under_their_object() -> None:
    assert thumbnails.thumbnail_key("u/k", 128) == "u/k.thumbs/w128"
    assert thumbnails.thumbnail_key("u/k", 128).startswith(lifecycle.thumbnail_prefix("u/k"))


async def test_a_thumbnail_is_made_once_then_read_from_storage() -> None:
    store = _Store({"u/k": _png(600)})

    first = await thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128)  # type: ignore[arg-type]
    store.reads.clear()
    second = await thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128)  # type: ignore[arg-type]

    assert first is not None and second == first
    assert first[1] == "image/jpeg"
    assert max(Image.open(io.BytesIO(first[0])).size) == 128
    assert store.reads == ["u/k.thumbs/w128"]  # the original is not downloaded again


async def test_a_missing_image_has_no_thumbnail() -> None:
    store = _Store({})
    assert await thumbnails.thumbnail_bytes(store, Settings(), "u/gone", 64) is None  # type: ignore[arg-type]


async def test_a_failed_thumbnail_store_still_answers() -> None:
    store = _Store({"u/k": _png(100)})
    store.write_bytes = AsyncMock(side_effect=OSError("disk full"))  # type: ignore[method-assign]

    thumb = await thumbnails.thumbnail_bytes(store, Settings(), "u/k", 64)  # type: ignore[arg-type]

    assert thumb is not None


async def test_delete_thumbnails_is_best_effort() -> None:
    gateway = MagicMock()
    gateway.delete_prefix = AsyncMock(side_effect=RuntimeError("storage down"))

    await lifecycle.delete_thumbnails(gateway, "u/k")

    gateway.delete_prefix.assert_awaited_once_with("u/k.thumbs/")


async def test_concurrent_cache_misses_share_the_original_read() -> None:
    store = _Store({"u/k": _png(600)})
    results = await asyncio.gather(
        *(
            thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128)  # type: ignore[arg-type]
            for _ in range(2)
        )
    )
    assert results[0] and results[0] == results[1]
    assert store.reads.count("u/k") == 1


async def test_concurrent_misses_share_the_result_even_when_storage_writes_fail() -> None:
    store = _Store({"u/k": _png(100)})
    store.write_bytes = AsyncMock(side_effect=OSError("disk full"))  # type: ignore[method-assign]
    results = await asyncio.gather(
        *(thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128) for _ in range(2))  # type: ignore[arg-type]
    )
    assert results[0] and results[0] == results[1]
    assert store.reads.count("u/k") == 1


async def test_cancelling_one_waiter_leaves_the_shared_resize_for_the_other() -> None:
    from unittest.mock import patch

    store = _Store({"u/k": _png(600)})
    started, finish = asyncio.Event(), asyncio.Event()
    original = thumbnails.run_blocking

    async def pause_resize(*args, **kwargs):
        started.set()
        await finish.wait()
        return await original(*args, **kwargs)

    async def fetch() -> tuple[bytes, str] | None:
        return await thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128)  # type: ignore[arg-type]

    with patch.object(thumbnails, "run_blocking", AsyncMock(side_effect=pause_resize)) as resize:
        first = asyncio.create_task(fetch())
        await asyncio.wait_for(started.wait(), 2)
        second = asyncio.create_task(fetch())
        await asyncio.sleep(0)  # The second cache miss joins the pending resize.
        first.cancel()
        finish.set()
        with pytest.raises(asyncio.CancelledError):
            await first
        image = await second
        assert image is not None and image[1] == "image/jpeg"
        assert store.reads.count("u/k") == 1
        resize.assert_awaited_once()
        # A later cache miss must start fresh, not reuse a settled in-flight task.
        del store.objects[thumbnails.thumbnail_key("u/k", 128)]
        assert await fetch() == image
        assert store.reads.count("u/k") == 2 and resize.await_count == 2


@pytest.mark.parametrize("pause_at", ["resize", "write"])
async def test_thumbnail_miss_cannot_republish_a_deleted_photo(tmp_path, pause_at):
    from unittest.mock import patch

    from app.gateways.storage_gateway import LocalStorageGateway

    reader = LocalStorageGateway(tmp_path)
    deleter = LocalStorageGateway(tmp_path)
    settings = Settings()
    key = "owner/photo"
    await reader.write_bytes(key, _png(100))
    paused, resume = asyncio.Event(), asyncio.Event()
    target, name = (thumbnails, "run_blocking") if pause_at == "resize" else (reader, "write_bytes")
    original = getattr(target, name)

    async def pause(*args, **kwargs):
        paused.set()
        await resume.wait()
        return await original(*args, **kwargs)

    with (
        patch.object(target, name, side_effect=pause),
        patch.object(lifecycle, "get_storage_gateway", return_value=deleter),
    ):
        pending = asyncio.create_task(thumbnails.thumbnail_bytes(reader, settings, key, 128))
        try:
            await asyncio.wait_for(paused.wait(), 3)
            assert await lifecycle.delete_storage_keys(settings, [key]) == []
        finally:
            resume.set()
        result = await pending

    assert await reader.read_bytes(thumbnails.thumbnail_key(key, 128)) is None
    assert result is None


async def test_uncertain_original_queues_only_the_thumbnail_if_cleanup_fails(tmp_path):
    from unittest.mock import patch

    from app.gateways.storage_gateway import LocalStorageGateway, StorageUnavailableError

    store = LocalStorageGateway(tmp_path)
    await store.write_bytes("u/k", _png(100))
    with (
        patch.object(store, "object_size", side_effect=StorageUnavailableError("unavailable")),
        patch.object(store, "delete_bytes", side_effect=OSError("delete failed")),
        patch.object(lifecycle, "enqueue_failed_storage_deletes", AsyncMock()) as retry,
        pytest.raises(StorageUnavailableError),
    ):
        await thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128)
    retry.assert_awaited_once_with(["u/k.thumbs/w128"])
    assert await store.read_bytes("u/k")


@pytest.mark.parametrize("shutdown", [False, True])
async def test_timed_out_r2_put_cannot_restore_a_deleted_thumbnail(fake_redis, shutdown):
    import threading
    from unittest.mock import patch

    from botocore.exceptions import ClientError

    from app.core.background_tasks import drain_background_tasks
    from app.gateways.storage_gateway import R2StorageGateway

    key = "owner/photo"
    settings = Settings(r2_call_deadline_seconds=0.25)
    objects = {key: _png(100)}
    loop = asyncio.get_running_loop()
    started, published = asyncio.Event(), asyncio.Event()
    resume = threading.Event()

    def get(*, Bucket, Key):
        if Key not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(objects[Key])}

    def head(*, Bucket, Key):
        if Key not in objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(objects[Key])}

    def put(*, Bucket, Key, Body):
        loop.call_soon_threadsafe(started.set)
        assert resume.wait(5)
        objects[Key] = Body
        loop.call_soon_threadsafe(published.set)

    client = MagicMock()
    client.get_object.side_effect = get
    client.head_object.side_effect = head
    client.put_object.side_effect = put
    client.delete_object.side_effect = lambda *, Bucket, Key: objects.pop(Key, None)
    with patch("boto3.client", return_value=client):
        store = R2StorageGateway(settings)

    pending = asyncio.create_task(thumbnails.thumbnail_bytes(store, settings, key, 128))
    try:
        await asyncio.wait_for(started.wait(), 3)
        del objects[key]
        assert await asyncio.wait_for(pending, 3) is None
        assert not published.is_set()
        if shutdown:
            # The process drains background tasks before closing its storage pool.
            await drain_background_tasks(timeout_seconds=0)
            assert not published.is_set()
    finally:
        resume.set()
    await asyncio.wait_for(published.wait(), 3)
    await drain_background_tasks(timeout_seconds=3)
    if shutdown:
        queue = lifecycle.PENDING_STORAGE_DELETE_KEY
        thumb = thumbnails.thumbnail_key(key, 128)
        due = await fake_redis.zscore(queue, thumb)
        assert due is not None
        with patch.object(lifecycle, "get_storage_gateway", return_value=store):
            client.list_objects_v2.return_value = {}
            assert await lifecycle.retry_pending_storage_deletes(settings) == 0
            await fake_redis.zadd(queue, {thumb: 0})
            assert await lifecycle.retry_pending_storage_deletes(settings) == 1
    assert not objects
