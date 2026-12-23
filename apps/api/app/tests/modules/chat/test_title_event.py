"""A new chat's title reaches the phone with its turn, or in one request: never by polling.

2026-11-08 feature test: the phone read ``GET /chats/{id}`` every two seconds after a new
chat's first reply until the topic job's title landed (47 reads in one run, two for one
chat). The job now announces the title; the turn's stream sends it after ``done``, and a
phone with no such stream asks once, with ``wait_for_title``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
from functools import partial
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.modules.chat import title_event
from app.modules.chat.transport.stream_events import DoneEvent, after_done_events
from app.modules.chat.turn_outcome import TurnOutcome
from app.tests.api_support import api_user, app_with_user
from app.tests.fakes import FakeSessionCM

# What follows every saved reply with no follow-up questions (``follow_ups_event``).
_NO_FOLLOW_UPS = {"type": "related_prompts", "message_id": "reply", "prompts": []}


def _by_type(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """After-done events land in whichever order they finish."""
    return sorted(events, key=lambda event: str(event["type"]))


def _redis() -> Any:
    return fakeredis.aioredis.FakeRedis(decode_responses=True)


# ── the announcement ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_await_title_returns_the_title_the_topic_job_announced() -> None:
    redis, chat_id = _redis(), uuid4()

    async def announce_later() -> None:
        await asyncio.sleep(0.05)
        await title_event.announce_title(redis, chat_id, "Sourdough starter basics")

    later = asyncio.create_task(announce_later())
    assert await title_event.await_title(redis, chat_id, within=2.0) == "Sourdough starter basics"
    await later


@pytest.mark.asyncio
async def test_await_title_gives_up_when_no_title_comes() -> None:
    assert await title_event.await_title(_redis(), uuid4(), within=0.05) is None


@pytest.mark.asyncio
async def test_a_redis_failure_reads_as_no_title_yet() -> None:
    redis = MagicMock()
    redis.get = AsyncMock(side_effect=ConnectionError("redis down"))
    redis.set = AsyncMock(side_effect=ConnectionError("redis down"))
    await title_event.announce_title(redis, uuid4(), "Ignored")
    assert await title_event.await_title(redis, uuid4(), within=0.05) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("applied", [True, False])
async def test_the_topic_job_announces_only_a_title_it_applied(applied: bool) -> None:
    from app.modules.chat import titles

    redis, chat_id = _redis(), uuid4()
    with (
        patch.object(titles, "SessionLocal", side_effect=[FakeSessionCM(AsyncMock())]),
        patch.object(
            titles, "generate_title", AsyncMock(return_value=titles.ChatTitle("Bike chain fix"))
        ),
        patch(
            "app.modules.conversation.chats_repository.set_title_if_empty",
            AsyncMock(return_value=applied),
        ),
    ):
        await titles.generate_chat_title(
            Settings(),
            chat_id,
            "my bike chain keeps falling off",
            "Here is how",
            user_id=uuid4(),
            redis=redis,
        )
    expected = "Bike chain fix" if applied else None
    assert await title_event.await_title(redis, chat_id, within=0) == expected


# ── after done, on the turn's socket (one over a socket: test_client_message.py) ──


def test_done_announces_titles_only_for_a_saved_exchange_with_a_wait() -> None:
    first = TurnOutcome(message_id="reply", title_wait=lambda _wanted: _landed("Bike chain"))
    assert DoneEvent.from_outcome(first, title_follows=True).model_dump()["title_pending"] == "1"
    later = DoneEvent.from_outcome(TurnOutcome(message_id="reply"), title_follows=True)
    assert "title_pending" not in later.model_dump()
    # No transport support for a title event.
    assert "title_pending" not in DoneEvent.from_outcome(first).model_dump()
    # A reply still saving: the phone reloads the chat, which brings the title.
    saving = DoneEvent.from_outcome(first, persisting=True, title_follows=True)
    assert "title_pending" not in saving.model_dump()


def test_done_says_the_chat_is_being_named_on_either_transport() -> None:
    """ "hi" then "Explain photosynthesis" over SSE: the phone's one title wait went on "hi",
    and the subject's reply named the chat with no frame saying so."""
    named = TurnOutcome(message_id="reply", title_wait=lambda _wanted: _landed("Photosynthesis"))
    assert DoneEvent.from_outcome(named).model_dump()["title_due"] == "1"
    assert DoneEvent.from_outcome(named, title_follows=True).model_dump()["title_due"] == "1"
    assert "title_due" not in DoneEvent.from_outcome(TurnOutcome(message_id="reply")).model_dump()
    # Still saving: the phone keeps it for the reload that confirms the reply.
    assert DoneEvent.from_outcome(named, persisting=True).model_dump()["title_due"] == "1"


async def _landed(title: str | None) -> dict[str, Any]:
    return title_event.build_title_event(title)


@pytest.mark.asyncio
async def test_after_done_waits_for_the_title_when_the_transport_requests_it() -> None:
    redis, chat_id = _redis(), uuid4()
    started: list[UUID] = []

    async def wait(wanted: Callable[[], bool]) -> dict[str, Any]:
        started.append(chat_id)
        return await title_event.title_event(redis, chat_id, wanted)

    await title_event.announce_title(redis, chat_id, "Lighthouse at sunset")
    first = TurnOutcome(message_id="reply", title_wait=wait)
    # No transport request: no wait, and nothing was polled for it (the reply's follow-ups, none, still come).
    assert [event async for event in after_done_events(first)] == [_NO_FOLLOW_UPS]
    assert started == []
    events = [event async for event in after_done_events(first, title_wanted=lambda: True)]
    assert _by_type(events) == [_NO_FOLLOW_UPS, {"type": "title", "title": "Lighthouse at sunset"}]


@pytest.mark.asyncio
async def test_after_done_says_when_no_title_came() -> None:
    with patch.object(title_event, "TITLE_WAIT_SECONDS", 0.05):
        first = TurnOutcome(
            message_id="reply", title_wait=partial(title_event.title_event, _redis(), uuid4())
        )
        events = [event async for event in after_done_events(first, title_wanted=lambda: True)]
    assert _by_type(events) == [_NO_FOLLOW_UPS, {"type": "title", "title": None}]


@pytest.mark.asyncio
async def test_the_title_wait_ends_with_its_socket() -> None:
    redis = MagicMock()
    redis.get = AsyncMock(return_value=None)
    # The phone closed the socket: the wait stops after its look, not 8 s later.
    assert await title_event.await_title(redis, uuid4(), wanted=lambda: False) is None
    assert redis.get.await_count == 1


# ── once, over HTTP ───────────────────────────────────────────────────────────


def _untitled_chat(chat_id: UUID) -> Any:
    from app.models.orm import Chat

    chat = MagicMock(spec=Chat)
    chat.id = chat_id
    chat.title = None
    chat.model = "free-chat"
    chat.pinned = False
    chat.archived = False
    chat.created_at = datetime(2026, 11, 8)
    chat.updated_at = datetime(2026, 11, 8)
    return chat


def _rows(*lines: str, stopped: str | None = None) -> AsyncMock:
    """The chat's messages as the title wait reads them: user lines, each answered, then
    ``stopped``, a line whose reply was stopped before any text was saved."""
    from app.models.orm import Message

    rows = []
    for line in lines:
        rows += [Message(role="user", content=line), Message(role="assistant", content="Sure.")]
    if stopped is not None:
        rows.append(Message(role="user", content=stopped))
    return AsyncMock(return_value=rows)


_A_SUBJECT = "app.modules.conversation.history.recent_messages"


@pytest.mark.parametrize("wait", [True, False])
def test_get_chat_waits_for_a_new_chats_title_only_when_asked(wait: bool) -> None:
    from app.core.deps import get_redis

    chat_id, redis = uuid4(), _redis()
    app = app_with_user(api_user())
    app.dependency_overrides[get_redis] = lambda: redis

    async def announce_soon() -> None:
        await asyncio.sleep(0.1)
        await title_event.announce_title(redis, chat_id, "Picture of a red panda")

    async def read_chat(*_args: Any, **_kwargs: Any) -> Any:
        asyncio.get_running_loop().create_task(announce_soon())
        return _untitled_chat(chat_id)

    with (
        patch("app.modules.conversation.chats_repository.get_by_id", read_chat),
        patch(_A_SUBJECT, _rows("Draw a red panda")),
    ):
        query = "?wait_for_title=true" if wait else ""
        response = TestClient(app).get(
            f"/chats/{chat_id}{query}", headers={"Authorization": "Bearer tok"}
        )
    assert response.status_code == 200
    assert response.json()["title"] == ("Picture of a red panda" if wait else None)


def test_get_chat_reads_the_row_again_when_no_title_was_announced() -> None:
    """The topic job wrote the title, but its announcement failed (Redis): the row has it."""
    from app.core.deps import get_redis

    chat_id = uuid4()
    titled = _untitled_chat(chat_id)
    titled.title = "Written, not announced"
    app = app_with_user(api_user())
    app.dependency_overrides[get_redis] = _redis
    reads = AsyncMock(side_effect=[_untitled_chat(chat_id), titled])
    with (
        patch("app.modules.conversation.chats_repository.get_by_id", reads),
        patch(_A_SUBJECT, _rows("Explain entropy")),
        patch.object(title_event, "TITLE_WAIT_SECONDS", 0.05),
    ):
        response = TestClient(app).get(
            f"/chats/{chat_id}?wait_for_title=true", headers={"Authorization": "Bearer tok"}
        )
    assert response.status_code == 200
    assert response.json()["title"] == "Written, not announced"
    assert reads.await_count == 2


async def test_the_title_wait_reads_the_user_before_its_rollback_expires_them() -> None:
    """A rollback expires the session's rows: the user's id, read after it, is a lazy load the
    async session refuses (``MissingGreenlet``), and the phone got a 500 for a new chat."""
    from app.modules.chat import service

    chat_id, user_id = uuid4(), uuid4()
    expired = {"now": False}

    class _User:
        @property
        def id(self) -> Any:
            if expired["now"]:
                raise RuntimeError("expired row read after the rollback")
            return user_id

    session = MagicMock()
    session.rollback = AsyncMock(side_effect=lambda: expired.update(now=True))
    titled = _untitled_chat(chat_id)
    titled.title = "Written, not announced"
    reads = AsyncMock(side_effect=[_untitled_chat(chat_id), titled])
    with (
        patch("app.modules.conversation.history.get_chat", reads),
        patch(_A_SUBJECT, _rows("Explain entropy")),
        patch.object(service, "await_title", AsyncMock(return_value=None)),
    ):
        chat = await service.get_chat_awaiting_title(session, _redis(), _User(), chat_id)  # type: ignore[arg-type]

    assert chat.title == "Written, not announced"
    assert [c.args[2] for c in reads.await_args_list] == [user_id, user_id]


@pytest.mark.parametrize(
    ("lines", "stopped"),
    [(("Hi!",), None), (("Hi!", "Thanks!"), None), ((), None), (("Hi!",), "Explain entropy")],
)
async def test_a_chat_of_small_talk_answers_the_title_wait_at_once(
    lines: tuple[str, ...], stopped: str | None
) -> None:
    """Greetings queue no topic job, so nothing will be announced: reopened any time later,
    the chat said "Generating title…" for the whole 8 s wait and then had none (review of
    #3201). It answers at once, untitled, without waiting or holding the session. So does a
    question stopped before its reply: no job names a chat from a line with no answer."""
    from app.modules.chat import service

    chat_id = uuid4()
    session = MagicMock()
    session.rollback = AsyncMock()
    waited = AsyncMock(return_value="never")
    with (
        patch(
            "app.modules.conversation.history.get_chat",
            AsyncMock(return_value=_untitled_chat(chat_id)),
        ),
        patch(_A_SUBJECT, _rows(*lines, stopped=stopped)),
        patch.object(service, "await_title", waited),
    ):
        chat = await service.get_chat_awaiting_title(session, _redis(), api_user(), chat_id)

    assert chat.title is None
    waited.assert_not_awaited()
    session.rollback.assert_not_awaited()


async def test_a_line_with_a_subject_after_small_talk_waits_for_its_title() -> None:
    from app.modules.chat import service

    chat_id = uuid4()
    session = MagicMock()
    session.rollback = AsyncMock()
    with (
        patch(
            "app.modules.conversation.history.get_chat",
            AsyncMock(return_value=_untitled_chat(chat_id)),
        ),
        patch(_A_SUBJECT, _rows("Hi!", "Ayúdame con mi tarea de química")),
        patch.object(service, "await_title", AsyncMock(return_value="Tarea de química")),
    ):
        chat = await service.get_chat_awaiting_title(session, _redis(), api_user(), chat_id)

    assert chat.title == "Tarea de química"


@pytest.mark.parametrize(
    ("title", "noted", "waits"),
    [
        ("Greeting", "Greeting", True),
        ("Photo", "Photo", True),
        # Named "Greeting" by the user (no note), or a real name: nothing is coming.
        ("Greeting", None, False),
        ("Entropy", None, False),
    ],
)
async def test_a_placeholder_being_replaced_is_waited_past(
    title: str, noted: str | None, waits: bool
) -> None:
    """ "Ayúdame con mi tarea" (Greeting), then a question over SSE: its ``done`` says
    ``title_due`` and the phone asks once; the read answered "Greeting" at once."""
    from app.modules.chat import service, title_placeholder

    chat_id, redis = uuid4(), _redis()
    if noted is not None:
        await title_placeholder.remember_placeholder(redis, chat_id, noted)
    chat = _untitled_chat(chat_id)
    chat.title = title
    session = MagicMock()
    session.rollback = AsyncMock()
    waited = AsyncMock(return_value="Photosynthesis")
    with (
        patch("app.modules.conversation.history.get_chat", AsyncMock(return_value=chat)),
        patch.object(service, "await_title", waited),
    ):
        named = await service.get_chat_awaiting_title(session, redis, api_user(), chat_id)

    assert named.title == ("Photosynthesis" if waits else title)
    assert waited.await_count == (1 if waits else 0)


@pytest.mark.parametrize("streaming", [True, False])
async def test_unanswered_question_waits_only_while_streaming(streaming):
    from app.models.orm import Message
    from app.modules.chat import service

    user = MagicMock(id=uuid4())
    chat_id = uuid4()
    with (
        patch(
            "app.modules.conversation.history.get_chat",
            AsyncMock(return_value=_untitled_chat(chat_id)),
        ),
        patch(
            _A_SUBJECT, AsyncMock(return_value=[Message(role="user", content="Explain entropy")])
        ),
        patch.object(service, "await_title", AsyncMock(return_value=None)) as wait,
    ):
        redis = _redis()
        if streaming:
            await redis.set(f"chatprep:{chat_id}", "locked")
        await service.get_chat_awaiting_title(AsyncMock(), redis, user, chat_id)
    assert wait.await_count == int(streaming)


async def test_sse_stops_waiting_for_the_title_once_the_client_left():
    """The reply's disconnect watcher ends with the reply: a client gone during the title
    wait kept the wait running its full length (review of #3201)."""
    import json

    from app.modules.chat.transport.stream_api import _stream_tokens_sse

    wanted: list[bool] = []

    async def wait(still_wanted):
        for _ in range(40):
            wanted.append(still_wanted())
            if not wanted[-1]:
                return {"type": "title", "title": None}
            await asyncio.sleep(0.05)
        return {"type": "title", "title": "Too late"}

    async def turn(outcome, *_callbacks):
        outcome.message_id = "reply"
        outcome.title_wait = wait
        yield "Plants use sunlight"

    request = AsyncMock()
    # Here through the reply; gone once the title wait has begun.
    request.is_disconnected.side_effect = lambda: bool(wanted)
    frames = [
        json.loads(line.split("data:", 1)[1])
        async for line in _stream_tokens_sse(chat_id=uuid4(), stream_factory=turn, request=request)
        if "data:" in line
    ]
    assert wanted[-1] is False and len(wanted) < 40
    assert {"type": "title", "title": "Too late"} not in frames


async def test_sse_delivers_a_title_after_a_later_exchange():
    import json

    from app.modules.chat.transport.stream_api import _stream_tokens_sse

    async def turn(outcome, *_callbacks):
        outcome.message_id = "reply"
        outcome.title_wait = lambda _wanted: _landed("Photosynthesis")
        yield "Plants use sunlight"

    request = AsyncMock()
    request.is_disconnected.return_value = False
    frames = [
        json.loads(line.split("data:", 1)[1])
        async for line in _stream_tokens_sse(chat_id=uuid4(), stream_factory=turn, request=request)
        if "data:" in line
    ]
    done = next(frame for frame in frames if frame["type"] == "done")
    assert done["title_pending"] == "1"
    assert {"type": "title", "title": "Photosynthesis"} in frames[frames.index(done) + 1 :]


@pytest.mark.asyncio
async def test_closing_after_followups_stops_title_polling() -> None:
    from app.modules.chat.transport.stream_api import _after_done_lines

    started, check, stopped = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def title(wanted: Callable[[], bool]) -> dict[str, Any]:
        started.set()
        await check.wait()
        if not wanted():
            stopped.set()
        return {"type": "title", "title": None}

    outcome = TurnOutcome()
    outcome.message_id = "reply"
    outcome.title_wait = title
    request = MagicMock(is_disconnected=AsyncMock(return_value=False))
    lines = _after_done_lines(outcome, request, asyncio.Event(), asyncio.Event())
    async with asyncio.timeout(2):
        assert "related_prompts" in await anext(lines)
        await started.wait()
        await lines.aclose()
        check.set()
        await stopped.wait()
