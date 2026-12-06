"""A forget in chat ("stop mentioning my job" included: it deletes the fact too, owner,
2026-12-05) is done before the reply, which is told only what was removed; it works under the spend cap; a "remember" at the cap says memory is full
(pre-launch review H6 and the cap medium)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.exceptions import RedisUnavailableError
from app.models.orm import User
from app.modules.memory import chat_command
from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult
from app.tests.fakes import FakeSessionCM, fake_session

_REACT = "User uses React"
_NATIVE = "User builds Recall with React Native and FastAPI"
_JOB = "User works as a nurse"


def _row(text: str, status: str = "active", importance: float = 0.5) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(), type="fact", topic="notes", text=text, status=status, importance=importance
    )


def _user() -> User:
    return User(id=uuid4(), email="u@example.com", memory_enabled=True)


def _ops(*pairs: tuple[str, str]) -> MemoryFactUpdateResult:
    return MemoryFactUpdateResult(
        ops=[
            MemoryFactOp.model_validate({"op": op, "confidence": 1.0, "match_text": match})
            for op, match in pairs
        ]
    )


@contextmanager
def _memory(rows, *, model=None, lock="token"):
    """The user's facts; ``apply`` removes what its writes name, as the repository does."""
    state = {"rows": list(rows)}

    async def listed(*_args, include_muted=True, **_kwargs):
        shown = {"active", "muted"} if include_muted else {"active"}
        return [row for row in state["rows"] if row.status in shown]

    async def apply(_settings, *, writes, **_kwargs):
        named = {write.match_text: write.op for write in writes}
        assert set(named.values()) <= {"delete"}
        state["rows"] = [row for row in state["rows"] if row.text not in named]

    take = (
        AsyncMock(side_effect=RedisUnavailableError())
        if lock == "down"
        else AsyncMock(side_effect=lock)
        if isinstance(lock, list)
        else AsyncMock(return_value=lock)
    )
    with (
        patch.object(chat_command, "SessionLocal", lambda: FakeSessionCM(fake_session())),
        patch.object(chat_command.memories_repo, "list_for_user", listed),
        patch.object(chat_command, "apply_memory_facts", AsyncMock(side_effect=apply)) as applied,
        patch.object(chat_command.locks, "take_memory_write_lock", take),
        patch.object(chat_command.locks, "release_memory_write_lock", AsyncMock()),
        patch.object(chat_command.memories_repo, "note_manual_edit", AsyncMock()) as stamped,
        patch.object(chat_command, "LOCK_WAIT_SECONDS", 0),
        patch.object(
            chat_command.memory_llm, "instruct_memory", AsyncMock(return_value=model)
        ) as instruct,
    ):
        applied.stamped = stamped
        yield applied, instruct


async def _run(line: str, *, wait: float = 0.0, **kwargs):
    return await chat_command.apply_chat_command(
        Settings(memory_chat_command_lock_seconds=wait), _user(), line, chat_id=uuid4(), **kwargs
    )


@pytest.mark.parametrize(
    ("line", "model", "facts"),
    [
        # The model names the fact exactly.
        ("Forget that I use React", _ops(("delete", _REACT)), (_REACT,)),
        # A model guess that is no saved fact, or only part of one, is not applied; the
        # user's own words then name the fact.
        ("Forget that I use React", _ops(("delete", "User uses React Native")), (_REACT,)),
        ("Forget that I use React", None, (_REACT,)),
        ("forget my job", _ops(("delete", _JOB)), (_JOB,)),
    ],
)
async def test_a_forget_is_done_before_the_reply_and_says_what_went(line, model, facts):
    with _memory([_row(_REACT), _row(_NATIVE), _row(_JOB)], model=model) as (applied, _):
        done = await _run(line)
    assert done is not None
    assert (done.command, done.outcome, done.facts) == ("forget", "removed", facts)
    assert applied.await_args.kwargs["manual_edit"] is True


async def test_a_forget_under_the_spend_cap_asks_no_model_and_still_forgets():
    with _memory([_row(_REACT), _row(_NATIVE)], model=_ops(("delete", _REACT))) as (
        _,
        instruct,
    ):
        done = await _run("Please forget that I use React", spend_capped=True)
    instruct.assert_not_awaited()
    assert done is not None and done.facts == (_REACT,)


async def test_a_forget_that_names_no_saved_fact_removes_nothing_and_says_so():
    with _memory([_row(_JOB)], model=_ops()) as (applied, _):
        done = await _run("forget that I live in Paris")
    applied.assert_not_awaited()
    assert done is not None and (done.outcome, done.facts) == ("nothing", ())


@pytest.mark.parametrize(
    "model",
    [
        _ops(("delete", _JOB)),
        # A model that still answers "mute" names the same delete.
        _ops(("mute", _JOB)),
    ],
)
async def test_stop_mentioning_deletes_the_fact_as_a_forget_does(model):
    """Owner, 2026-12-05: "stop mentioning my job" forgets the job; nothing stays muted."""
    with _memory([_row(_JOB), _row(_REACT)], model=model) as (applied, _):
        done = await _run("stop mentioning my job", said_at=_SAID_AT)
    assert done is not None
    assert (done.command, done.outcome, done.facts) == ("stop_mentioning", "removed", (_JOB,))
    kwargs = applied.await_args.kwargs
    assert [(write.op, write.match_text) for write in kwargs["writes"]] == [("delete", _JOB)]
    # As a forget: a hand edit, cut off just before its own line.
    assert kwargs["manual_edit"] is True
    assert kwargs["edited_at"] == _CUTOFF


async def test_stop_mentioning_with_no_model_deletes_what_its_words_name():
    """The spend cap or a failed call: the user's own words name the fact, as a forget's do."""
    dog = "User has a dog named Max"
    with _memory([_row(dog), _row(_JOB)], model=None) as (applied, _):
        done = await _run("stop mentioning my dog Max")
    assert done is not None
    assert (done.command, done.outcome, done.facts) == ("stop_mentioning", "removed", (dog,))
    writes = applied.await_args.kwargs["writes"]
    assert [(write.op, write.match_text) for write in writes] == [("delete", dog)]


@pytest.mark.parametrize("lock", [None, "down"])
async def test_memory_that_cant_be_changed_is_unavailable_not_done(lock):
    with _memory([_row(_REACT)], model=_ops(("delete", _REACT)), lock=lock) as (applied, _):
        done = await _run("forget that I use React")
    applied.assert_not_awaited()
    assert done is not None and done.outcome == "unavailable"


async def test_a_failure_is_unavailable_and_never_raises():
    with (
        _memory([_row(_REACT)], model=_ops(("delete", _REACT))) as (applied, _),
    ):
        applied.side_effect = RuntimeError("db down")
        done = await _run("forget that I use React")
    assert done is not None and done.outcome == "unavailable"


@pytest.mark.parametrize(("count", "full"), [(149, False), (150, True)])
async def test_a_remember_at_the_cap_says_memory_is_full(count, full):
    with _memory([_row(f"User likes thing {n}") for n in range(count)]):
        done = await _run("Remember that I'm vegetarian")
    assert (done is not None and done.outcome == "full") is full


@pytest.mark.parametrize("line", ["what's the capital of France?", "actually I moved to Lyon"])
async def test_other_lines_do_nothing_before_the_reply(line):
    with _memory([_row(_JOB)]) as (applied, instruct):
        assert await _run(line) is None
    applied.assert_not_awaited()
    instruct.assert_not_awaited()


def test_removal_writes_take_only_exact_names_and_read_a_mute_as_a_delete():
    ops = _ops(
        ("delete", "user uses react."), ("delete", "User uses"), ("mute", _JOB), ("add", _NATIVE)
    ).ops
    writes = chat_command.removal_writes(ops, [_REACT, _NATIVE, _JOB])
    assert [(write.op, write.match_text) for write in writes] == [
        ("delete", _REACT),
        ("delete", _JOB),
    ]


async def test_a_forget_deletes_a_muted_fact_too():
    # A fact recheck muted is on no Memory page, but "forget" still reaches and deletes it.
    with _memory([_row(_JOB, status="muted")], model=_ops(("delete", _JOB))) as (applied, _):
        done = await _run("forget my job")
    assert done is not None
    assert (done.outcome, done.facts) == ("removed", (_JOB,))
    assert [write.op for write in applied.await_args.kwargs["writes"]] == ["delete"]


_ALLERGY = "User is allergic to peanuts"


@pytest.mark.parametrize(("importance", "shown"), [(0.5, False), (1.0, True)])
async def test_the_model_reads_no_unasked_private_fact_with_the_switch_off(importance, shown):
    rows = [_row(_JOB), _row(_ALLERGY, importance=importance)]
    with _memory(rows, model=_ops()) as (_, instruct):
        await _run("stop mentioning my work")
    texts = [fact["text"] for fact in instruct.await_args.kwargs["existing_facts"]]
    assert (_ALLERGY in texts) is shown
    assert _JOB in texts


_SAID_AT = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
_CUTOFF = _SAID_AT - timedelta(microseconds=1)


async def test_a_forget_waits_for_the_last_turns_pass_and_then_forgets():
    """S7: "remember …", then "forget that" while the remember turn's pass held the lock.
    The line waits for it, marked as waiting so background writers step aside, then
    forgets; it gave up after 3 s and said it couldn't."""
    waiting, cleared = AsyncMock(), AsyncMock()
    busy = [None, None, None, "token"]
    with (
        _memory([_row(_REACT)], model=_ops(("delete", _REACT)), lock=busy) as (_applied, _),
        patch.object(chat_command.locks, "note_user_write_waiting", waiting),
        patch.object(chat_command.locks, "clear_user_write_waiting", cleared),
    ):
        done = await _run("forget that I use React", wait=5.0)
    assert done is not None and (done.outcome, done.facts) == ("removed", (_REACT,))
    assert waiting.await_count == 3
    cleared.assert_awaited_once()


async def test_a_forget_past_its_wait_is_unavailable_and_stops_waiting():
    cleared = AsyncMock()
    with (
        _memory([_row(_REACT)], model=_ops(("delete", _REACT)), lock=None) as (applied, _),
        patch.object(chat_command.locks, "clear_user_write_waiting", cleared),
    ):
        done = await _run("forget that I use React", wait=0.05)
    assert done is not None and done.outcome == "unavailable"
    applied.assert_not_awaited()
    cleared.assert_awaited_once()


async def test_a_forget_stamps_the_edit_just_before_its_own_line():
    """No pass reads the "remember …" line before it again; the forget's own line is."""
    with _memory([_row(_REACT)], model=_ops(("delete", _REACT))) as (applied, _):
        await _run("forget that I use React", said_at=_SAID_AT)
    assert applied.await_args.kwargs["edited_at"] == _CUTOFF


@pytest.mark.parametrize(
    ("line", "said_at", "stamp"),
    [
        # The fact isn't saved yet (the remember turn's pass gave way, or has not run):
        # the cut-off keeps it from ever being saved.
        ("forget that I live in Paris", _SAID_AT, _CUTOFF),
        # The line's time unknown: the edit is stamped now.
        ("forget that I live in Paris", None, None),
        # A "forget …" beside a "stop mentioning …" is a forget all the same.
        ("forget that I live in Paris and stop mentioning my car", _SAID_AT, _CUTOFF),
    ],
)
async def test_a_forget_that_finds_nothing_still_cuts_off_the_lines_before_it(line, said_at, stamp):
    with _memory([_row(_JOB)], model=_ops()) as (applied, _):
        done = await _run(line, said_at=said_at)
    assert done is not None and done.outcome == "nothing"
    applied.assert_not_awaited()
    applied.stamped.assert_awaited_once()
    assert applied.stamped.await_args.kwargs["at"] == stamp


# daniel#129 (live chat, 2026-12-03): "ok. also forget the thing about my niece doing physics"
# missed the forget rule; the turn's forget read names it a forget (``forget_read``).
_NIECE = "ok. also forget the thing about my niece doing physics, not important"


@pytest.mark.parametrize(
    ("line", "model", "command"),
    [
        ("forget that my laptop wifi keeps dropping", _ops(), None),
        ("Forget that I use React", _ops(("delete", _REACT)), None),
        (_NIECE, _ops(), "forget"),
        # A forget in other words (owner, 2026-12-05).
        ("stop mentioning my job", _ops(("mute", _JOB)), None),
    ],
)
async def test_a_forget_records_its_time_for_the_recall_index(line, model, command):
    """A turn said before the forget, its index job pending, is not indexed afterwards: the
    forget's own time is recorded, not the memory edit stamp a Memory-page edit moves."""
    with (
        _memory([_row(_REACT), _row(_JOB)], model=model),
        patch.object(chat_command.history_rag, "note_forget", AsyncMock()) as note,
        patch.object(chat_command, "note_forget_ask", AsyncMock()) as kept,
    ):
        done = await _run(line, command=command, said_at=_SAID_AT)
    assert done is not None
    assert done.command in {"forget", "stop_mentioning"}
    assert note.await_args.args[1] == _CUTOFF
    # The line itself is kept, so a later line said in passing does not teach it back.
    assert kept.await_args.args[1] == line


async def test_an_unavailable_forget_records_nothing():
    with (
        _memory([_row(_REACT)], lock="down"),
        patch.object(chat_command.history_rag, "note_forget", AsyncMock()) as note,
        patch.object(chat_command, "note_forget_ask", AsyncMock()) as kept,
    ):
        done = await _run("forget that I use React")
    assert done is not None and done.outcome == "unavailable"
    note.assert_not_awaited()
    kept.assert_not_awaited()


async def test_a_stop_mentioning_that_names_nothing_saved_cuts_nothing_off():
    """ "stop mentioning my typos" names no saved fact: nothing is deleted, the lines before
    it are still read and indexed, and the reply says it will leave the thing out (review,
    #2866)."""
    with (
        _memory([_row(_JOB)], model=_ops()) as (applied, _),
        patch.object(chat_command.history_rag, "note_forget", AsyncMock()) as note,
        patch.object(chat_command, "note_forget_ask", AsyncMock()) as kept,
    ):
        done = await _run("stop mentioning my typos", said_at=_SAID_AT)
    assert done is not None
    assert (done.command, done.outcome, done.facts) == ("stop_mentioning", "nothing", ())
    applied.assert_not_awaited()
    applied.stamped.assert_not_awaited()
    note.assert_not_awaited()
    kept.assert_not_awaited()
