"""A chat "forget …" waits for the last turn's memory pass, and the pass gives way to it.

"Remember that I am studying for my grade 12 national exam in June", then "forget that I
am studying for the national exam" 10-20 s later: the remember turn's pass (or a new
account's history scan) held the memory write lock, the forget waited 3 s, said it
couldn't remove the fact, and the fact stayed (pre-launch test S7, 2026-12-01).
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from app.modules.memory import chat_command, locks


async def test_a_background_writer_takes_no_lock_while_a_forget_waits() -> None:
    user_id = uuid4()
    await locks.note_user_write_waiting(user_id)
    assert await locks.acquire_memory_write_lock(user_id) is None
    await locks.clear_user_write_waiting(user_id)
    token = await locks.acquire_memory_write_lock(user_id)
    assert token is not None
    await locks.release_memory_write_lock(user_id, token)


async def test_a_waiting_forgets_mark_lasts_while_it_waits() -> None:
    user_id = uuid4()
    assert await locks.user_write_waiting(user_id) is False
    await locks.note_user_write_waiting(user_id)
    assert await locks.user_write_waiting(user_id) is True
    await locks.clear_user_write_waiting(user_id)
    assert await locks.user_write_waiting(user_id) is False


async def test_a_holders_work_that_ends_is_its_result() -> None:
    async def work() -> str:
        return "facts"

    assert await locks.unless_user_waits(uuid4(), work(), after_seconds=0) == (True, "facts")


async def test_a_holders_work_gives_way_once_a_forget_has_waited() -> None:
    user_id = uuid4()
    stopped = asyncio.Event()

    async def model_call() -> str:
        try:
            await asyncio.sleep(30)
        finally:
            stopped.set()
        return "late"

    await locks.note_user_write_waiting(user_id)
    assert await locks.unless_user_waits(user_id, model_call(), after_seconds=0) == (False, None)
    assert stopped.is_set()


@pytest.mark.wall_clock
async def test_the_forget_gets_the_lock_from_a_pass_mid_model_call() -> None:
    """The race end to end on one Redis: a pass holds the lock through a slow model call;
    the forget waits, the pass gives way after the yield time, the forget gets the lock."""
    user_id = uuid4()
    token = await locks.take_memory_write_lock(user_id)
    assert token is not None

    async def remember_pass() -> bool:
        finished, _ = await locks.unless_user_waits(user_id, asyncio.sleep(30), after_seconds=0.3)
        await locks.release_memory_write_lock(user_id, token)
        return finished

    holder = asyncio.create_task(remember_pass())
    loop = asyncio.get_running_loop()
    started = loop.time()
    forget_token = await chat_command._lock(user_id, wait_seconds=5)
    waited = loop.time() - started
    assert forget_token is not None
    assert await holder is False
    assert waited < 2.5
    # The forget holds it now; the mark is gone, and the pass that gave way runs again later.
    assert await locks.user_write_waiting(user_id) is False
    await locks.release_memory_write_lock(user_id, forget_token)
