"""Thumbnails round up to a few stored sizes, are made once, and go with their object."""

import asyncio
import io
import threading
from unittest.mock import AsyncMock, MagicMock

import pytest
from PIL import Image

from app.core.config import Settings
from app.gateways.storage_gateway import R2StorageGateway
from app.modules.attachments import thumbnails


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

    async def write_bytes(self, key: str, data: bytes) -> None:
        self.objects[key] = data

    async def object_size(self, key: str) -> int | None:
        data = self.objects.get(key)
        return None if data is None else len(data)

    async def delete_bytes(self, key: str) -> None:
        self.objects.pop(key, None)

    async def delete_prefix(self, prefix: str) -> int:
        gone = [key for key in self.objects if key.startswith(prefix)]
        for key in gone:
            del self.objects[key]
        return len(gone)


@pytest.mark.parametrize(
    "width, edge",
    [(None, None), (0, None), (-5, None), (1, 64), (64, 64), (65, 128), (300, 384), (9000, 512)],
)
def test_thumbnail_edge_rounds_up_to_a_stored_size(width: int | None, edge: int | None) -> None:
    assert thumbnails.thumbnail_edge(width) == edge


def test_thumbnails_live_under_their_object() -> None:
    assert thumbnails.thumbnail_key("u/k", 128) == "u/k.thumbs/w128"
    assert thumbnails.thumbnail_key("u/k", 128).startswith(thumbnails.thumbnail_prefix("u/k"))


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


async def test_a_thumbnail_made_while_its_image_was_deleted_is_not_kept() -> None:
    """Review of #3191: a Library delete removes the original and the thumbnail prefix while a
    cache miss resizes the bytes it already read; the copy written after must not survive."""
    store = _Store({"u/k": _png(300)})
    real_write = store.write_bytes

    async def write_after_the_delete(key: str, data: bytes) -> None:
        await store.delete_bytes("u/k")
        await thumbnails.delete_thumbnails(store, "u/k")  # type: ignore[arg-type]
        await real_write(key, data)

    store.write_bytes = write_after_the_delete  # type: ignore[method-assign]
    thumb = await thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128)  # type: ignore[arg-type]

    assert thumb is not None  # The request that made it still gets its answer.
    assert store.objects == {}


@pytest.mark.parametrize("original_gone", [True, False])
async def test_a_failed_take_back_is_queued_only_for_an_original_confirmed_gone(
    monkeypatch: pytest.MonkeyPatch, original_gone: bool
) -> None:
    """Review of #3191: with the row and the original gone, a take-back that failed left the
    copy for good (nothing else finds it). It is queued with the deletes to retry; an original
    still there is never queued, as the retry deletes it."""
    queued = AsyncMock()
    monkeypatch.setattr(thumbnails, "enqueue_failed_storage_deletes", queued)
    store = _Store({} if original_gone else {"u/k": _png(300)})
    store.delete_bytes = AsyncMock(side_effect=OSError("R2 down"))  # type: ignore[method-assign]

    await thumbnails._unless_deleted_meanwhile(store, "u/k", "u/k.thumbs/w128")  # type: ignore[arg-type]

    if original_gone:
        queued.assert_awaited_once_with(["u/k"])
    else:
        queued.assert_not_awaited()
        store.delete_bytes.assert_not_awaited()


async def test_a_thumbnail_of_an_image_still_there_is_kept() -> None:
    store = _Store({"u/k": _png(300)})
    await thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128)  # type: ignore[arg-type]
    assert set(store.objects) == {"u/k", "u/k.thumbs/w128"}


async def test_delete_thumbnails_is_best_effort() -> None:
    gateway = MagicMock()
    gateway.delete_prefix = AsyncMock(side_effect=RuntimeError("storage down"))

    await thumbnails.delete_thumbnails(gateway, "u/k")

    gateway.delete_prefix.assert_awaited_once_with("u/k.thumbs/")


async def test_concurrent_cache_misses_share_the_original_read() -> None:
    import asyncio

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
    import asyncio

    store = _Store({"u/k": _png(100)})
    store.write_bytes = AsyncMock(side_effect=OSError("disk full"))  # type: ignore[method-assign]
    results = await asyncio.gather(
        *(thumbnails.thumbnail_bytes(store, Settings(), "u/k", 128) for _ in range(2))  # type: ignore[arg-type]
    )
    assert results[0] and results[0] == results[1]
    assert store.reads.count("u/k") == 1


@pytest.mark.parametrize("delete_fails", [True, False])
async def test_failed_head_can_only_remove_the_thumbnail(
    monkeypatch: pytest.MonkeyPatch, delete_fails: bool
) -> None:
    queued = AsyncMock()
    monkeypatch.setattr(thumbnails, "enqueue_failed_storage_deletes", queued)
    store = _Store({"u/k": _png(300)})
    store.object_size = AsyncMock(side_effect=OSError("HEAD failed"))  # type: ignore[method-assign]
    store.delete_bytes = AsyncMock(side_effect=OSError("delete failed") if delete_fails else None)  # type: ignore[method-assign]
    await thumbnails._unless_deleted_meanwhile(store, "u/k", "u/k.thumbs/w128")  # type: ignore[arg-type]
    store.delete_bytes.assert_awaited_once_with("u/k.thumbs/w128")
    if delete_fails:
        queued.assert_awaited_once_with(["u/k.thumbs/w128"])
    else:
        queued.assert_not_awaited()


@pytest.mark.parametrize("shutdown", [False, True])
async def test_late_r2_thumbnail_put_is_taken_back_after_original_deletion(monkeypatch, shutdown):
    gateway = object.__new__(R2StorageGateway)
    gateway._deadline = 0.03
    gateway._bucket = "files"
    gateway._client = MagicMock()
    release = threading.Event()
    started = threading.Event()
    deleted = threading.Event()
    objects = {"u/k": _png(100)}
    key = thumbnails.thumbnail_key("u/k", 64)

    def put(*, Bucket, Key, Body):
        started.set()
        assert release.wait(5)
        objects[Key] = Body

    def delete(*, Bucket, Key):
        objects.pop(Key)
        deleted.set()

    gateway._client.put_object.side_effect = put
    monkeypatch.setattr(gateway, "read_bytes", AsyncMock(side_effect=objects.get))
    gateway._client.head_object.side_effect = FileNotFoundError()
    gateway._client.delete_object.side_effect = delete
    try:
        assert await thumbnails.thumbnail_bytes(gateway, Settings(), "u/k", 64)
        assert await asyncio.to_thread(started.wait, 2)
        objects.clear()
        if shutdown:
            task = next(t for t in asyncio.all_tasks() if t.get_name() == "verify-derived-write")
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    finally:
        release.set()
    assert await asyncio.to_thread(deleted.wait, 2)
    assert key not in objects


async def test_r2_worker_keeps_the_thumbnail_when_its_source_exists():
    gateway = object.__new__(R2StorageGateway)
    gateway._deadline = 5
    gateway._bucket = "files"
    gateway._client = MagicMock()
    gateway._client.head_object.return_value = {"ContentLength": 42}
    verify = AsyncMock()
    await gateway.write_derived_bytes("u/k.thumbs/w128", b"preview", "u/k", verify)
    gateway._client.put_object.assert_called_once_with(
        Bucket="files", Key="u/k.thumbs/w128", Body=b"preview"
    )
    gateway._client.head_object.assert_called_once_with(Bucket="files", Key="u/k")
    gateway._client.delete_object.assert_not_called()
    verify.assert_not_awaited()
