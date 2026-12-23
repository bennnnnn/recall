"""A chat titled from "hi" is titled again by its first turn with a subject, once.

2026-11-28: chats that opened with a greeting kept the title "Greeting" after the user's
real question, so the drawer and memory's "From" links said "Greeting". The topic job now
says when its turn had nothing to name and leaves a note (``title_placeholder``); later
turns ask again while it stands, never over a name the user gave.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import fakeredis.aioredis
import pytest

from app.core.config import Settings
from app.models.orm import Message
from app.modules.chat import post_turn, title_placeholder, title_turns, titles
from app.modules.chat import service as chats_service
from app.modules.chat.titles import ChatTitle
from app.modules.chat.turn_prep import StreamContext
from app.modules.conversation import history as conversation_history
from app.modules.conversation import service as conversation_service
from app.services import quota as quota_service
from app.tests.fakes import FakeSessionCM, make_user, redis_mock
from app.tests.job_fakes import patch_job_enqueue

_USER = UUID(int=1)
_CHAT = UUID(int=2)
_ASSISTANT = UUID(int=3)
_SMALL_TALK = ChatTitle("Greeting", nothing_to_name=True)


def _redis() -> Any:
    return fakeredis.aioredis.FakeRedis(decode_responses=True)


# ── the note ──────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_note_stands_for_its_tries_and_then_goes() -> None:
    redis, chat_id = _redis(), uuid4()
    assert await title_placeholder.placeholder_title(redis, chat_id) is None
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")
    for _ in range(title_placeholder.RETITLE_TRIES - 1):
        assert await title_placeholder.placeholder_title(redis, chat_id) == "Greeting"
        await title_placeholder.count_try(redis, chat_id)
    assert await title_placeholder.placeholder_title(redis, chat_id) == "Greeting"
    await title_placeholder.count_try(redis, chat_id)
    assert await title_placeholder.placeholder_title(redis, chat_id) is None
    assert await redis.exists(f"chat_title_placeholder:{chat_id}") == 0


@pytest.mark.asyncio
async def test_a_try_on_a_note_already_gone_leaves_nothing_behind() -> None:
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.count_try(redis, chat_id)
    assert await redis.exists(f"chat_title_placeholder:{chat_id}") == 0


@pytest.mark.asyncio
async def test_the_note_reads_as_none_when_redis_is_down() -> None:
    redis = redis_mock()
    redis.hgetall.side_effect = ConnectionError("redis down")
    redis.delete.side_effect = ConnectionError("redis down")
    assert await title_placeholder.placeholder_title(redis, uuid4()) is None
    await title_placeholder.forget_placeholder(redis, uuid4())


# ── the topic job ─────────────────────────────────────────────────────────────


async def _title(
    title: ChatTitle | None,
    *,
    redis: Any,
    chat_id: UUID,
    replaces: str | None = None,
    set_if_empty: bool = True,
    replaced: bool = True,
) -> tuple[bool, AsyncMock, AsyncMock]:
    set_title = AsyncMock(return_value=set_if_empty)
    replace = AsyncMock(return_value=replaced)
    with (
        patch.object(titles, "SessionLocal", side_effect=lambda: FakeSessionCM(AsyncMock())),
        patch.object(titles, "generate_title", AsyncMock(return_value=title)),
        patch("app.modules.conversation.chats_repository.set_title_if_empty", set_title),
        patch("app.modules.conversation.chats_repository.replace_title", replace),
    ):
        applied = await titles.generate_chat_title(
            Settings(),
            chat_id,
            "I want to start a fishing company on Lake Tana",
            "Here is a plan.",
            user_id=_USER,
            redis=redis,
            replaces=replaces,
        )
    return applied, set_title, replace


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("title", "noted"),
    [(_SMALL_TALK, "Greeting"), (ChatTitle("Fishing company on Lake Tana"), None)],
)
async def test_a_first_title_from_small_talk_leaves_a_note(
    title: ChatTitle, noted: str | None
) -> None:
    redis, chat_id = _redis(), uuid4()
    applied, _, _ = await _title(title, redis=redis, chat_id=chat_id)
    assert applied is True
    assert await title_placeholder.placeholder_title(redis, chat_id) == noted


@pytest.mark.asyncio
async def test_a_title_the_user_beat_leaves_no_note() -> None:
    redis, chat_id = _redis(), uuid4()
    applied, _, _ = await _title(_SMALL_TALK, redis=redis, chat_id=chat_id, set_if_empty=False)
    assert applied is False
    assert await title_placeholder.placeholder_title(redis, chat_id) is None


@pytest.mark.asyncio
async def test_a_later_turn_with_a_subject_replaces_the_placeholder_once() -> None:
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")
    applied, set_title, replace = await _title(
        ChatTitle("Fishing company on Lake Tana"),
        redis=redis,
        chat_id=chat_id,
        replaces="Greeting",
    )
    assert applied is True
    set_title.assert_not_awaited()
    replace.assert_awaited_once()
    assert replace.await_args is not None
    assert replace.await_args.args[2:] == ("Greeting", "Fishing company on Lake Tana")
    assert replace.await_args.kwargs["user_id"] == _USER
    # Named now: no later turn asks again.
    assert await title_placeholder.placeholder_title(redis, chat_id) is None
    assert await redis.get(f"chat_title_ready:{chat_id}") == "Fishing company on Lake Tana"


@pytest.mark.asyncio
async def test_a_rename_in_between_wins_over_the_later_title() -> None:
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")
    applied, _, replace = await _title(
        ChatTitle("Fishing company on Lake Tana"),
        redis=redis,
        chat_id=chat_id,
        replaces="Greeting",
        replaced=False,
    )
    assert applied is False
    replace.assert_awaited_once()
    assert await title_placeholder.placeholder_title(redis, chat_id) is None
    assert await redis.get(f"chat_title_ready:{chat_id}") is None


@pytest.mark.asyncio
async def test_a_later_turn_that_still_names_nothing_is_a_try_and_writes_nothing() -> None:
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")
    applied, set_title, replace = await _title(
        _SMALL_TALK, redis=redis, chat_id=chat_id, replaces="Greeting"
    )
    assert applied is False
    set_title.assert_not_awaited()
    replace.assert_not_awaited()
    assert await redis.hget(f"chat_title_placeholder:{chat_id}", "tries") == "1"


@pytest.mark.asyncio
async def test_the_users_own_words_never_replace_the_placeholder() -> None:
    """The model's name was rejected and the user's words stood in ("Ok thanks"): a try,
    so the turn that does name something still renames the chat."""
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")
    applied, _, replace = await _title(
        ChatTitle("Ok thanks", fallback=True), redis=redis, chat_id=chat_id, replaces="Greeting"
    )
    assert applied is False
    replace.assert_not_awaited()
    assert await title_placeholder.placeholder_title(redis, chat_id) == "Greeting"


@pytest.mark.asyncio
async def test_a_queued_retitle_whose_note_is_gone_asks_no_model() -> None:
    """Renamed by the user (or named by another turn) before the job ran: nothing to replace."""
    redis, chat_id = _redis(), uuid4()
    generate = AsyncMock(return_value=ChatTitle("Fishing company on Lake Tana"))
    with patch.object(titles, "generate_title", generate):
        applied = await titles.generate_chat_title(
            Settings(),
            chat_id,
            "fishing on Lake Tana",
            "Here is a plan.",
            user_id=_USER,
            redis=redis,
            replaces="Greeting",
        )
    assert applied is False
    generate.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("small_talk", ["ok thanks!", "thanks", "oh really?", "how are you", "yes"])
async def test_small_talk_names_nothing_before_any_model_call(small_talk: str) -> None:
    complete = AsyncMock(return_value="Thanks")
    with patch("app.gateways.litellm_gateway.complete_text", complete):
        title = await titles.generate_title(
            Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test"), small_talk, "Sure!"
        )
    assert title == _SMALL_TALK
    complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_renaming_a_chat_drops_its_note() -> None:
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")
    chat = SimpleNamespace(id=chat_id, title="Greeting")
    with (
        patch.object(chats_service, "get_chat", AsyncMock(return_value=chat)),
        patch.object(conversation_service, "set_title", AsyncMock(return_value=chat)) as set_title,
        patch.object(conversation_service, "forget_chat") as forget_chat,
    ):
        await chats_service.rename_chat(AsyncMock(), redis, make_user(), chat_id, "Greeting")
    set_title.assert_awaited_once()
    assert await title_placeholder.placeholder_title(redis, chat_id) is None
    # The copy a new chat's next turn reads held no name: it asked for a title in vain.
    forget_chat.assert_called_once_with(chat_id)


# ── which turns ask ───────────────────────────────────────────────────────────


def _turn(
    *,
    run_title: bool,
    chat_title: str | None,
    message: str = "I want to start a fishing company on Lake Tana",
) -> StreamContext:
    return StreamContext(
        user_id=_USER,
        chat_id=_CHAT,
        model="free-chat",
        prompt_messages=[],
        run_title=run_title,
        user_message_content=message,
        reserved_tokens=10,
        max_output_tokens=100,
        user=make_user(id=_USER, memory_enabled=True, locale="en"),
        assistant_message_id=_ASSISTANT,
        prior_count=0 if run_title else 2,
        chat_title=chat_title,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("run_title", "chat_title", "noted", "spend_capped", "expected"),
    [
        # The chat's first reply: its title, as before.
        (True, None, None, False, (f"topic:{_CHAT}", None)),
        # A later turn in a chat titled from "hi": it asks once, replacing that title.
        (False, "Greeting", "Greeting", False, (f"topic:{_CHAT}:retitle:{_ASSISTANT}", "Greeting")),
        # A chat the user named "Greeting" has no note; a named chat is not read at all.
        (False, "Greeting", None, False, None),
        (False, "Fishing on Lake Tana", "Greeting", False, None),
        # A placeholder title the note does not name (the note is another placeholder's):
        # a retitle would replace a title the chat no longer has, and pay a model call for it.
        (False, "Photo", "Greeting", False, None),
        # While spending is paused: no title job.
        (False, "Greeting", "Greeting", True, None),
        # A turn saved without its chat's title (live talk, a picture, a send before the
        # first title landed) reads the note too.
        (False, None, "Greeting", False, (f"topic:{_CHAT}:retitle:{_ASSISTANT}", "Greeting")),
    ],
)
async def test_a_later_turn_asks_for_a_title_only_while_a_placeholder_stands(
    run_title: bool,
    chat_title: str | None,
    noted: str | None,
    spend_capped: bool,
    expected: tuple[str, str | None] | None,
) -> None:
    redis = _redis()
    if noted is not None:
        await title_placeholder.remember_placeholder(redis, _CHAT, noted)
    topics: list[tuple[str, str | None]] = []

    async def enqueue(_redis: object, name: str, payload: dict[str, str], dedupe_key=None):
        if name == "topic":
            topics.append((dedupe_key, payload.get("replaces")))

    with (
        patch_job_enqueue(enqueue),
        patch.object(
            quota_service,
            "global_spend_exceeded",
            AsyncMock(return_value=spend_capped),
        ),
    ):
        await post_turn.enqueue_post_turn_jobs(
            redis, Settings(), _turn(run_title=run_title, chat_title=chat_title), "Here is a plan."
        )
    assert topics == ([] if expected is None else [expected])


@pytest.mark.asyncio
async def test_the_topic_handler_passes_on_what_a_later_title_replaces() -> None:
    from app.background import handlers

    generate = AsyncMock(return_value=True)
    payload = {
        "chat_id": str(_CHAT),
        "user_id": str(_USER),
        "user_message": "I want to start a fishing company on Lake Tana",
        "assistant_message": "Here is a plan.",
        "replaces": "Greeting",
    }
    with (
        patch.object(handlers.chat_titles, "generate_chat_title", generate),
        patch.object(handlers.quota_service, "spend_pause_reason", AsyncMock(return_value=None)),
        patch.object(handlers, "get_redis_client", return_value=_redis()),
    ):
        await handlers._handle_topic(Settings(), payload)
    assert generate.await_args is not None
    assert generate.await_args.kwargs["replaces"] == "Greeting"


# ── the title a socket sends after the reply ────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("chat_title", "noted", "message", "waits"),
    [
        ("Greeting", "Greeting", "I want to start a fishing company on Lake Tana", True),
        ("Photo", "Photo", "I want to start a fishing company on Lake Tana", True),
        # The user named it "Greeting": no note, no wait.
        ("Greeting", None, "I want to start a fishing company on Lake Tana", False),
        (
            "Fishing on Lake Tana",
            "Greeting",
            "I want to start a fishing company on Lake Tana",
            False,
        ),
        # A note for another title than the chat's: not this placeholder's, no wait.
        ("Photo", "Greeting", "I want to start a fishing company on Lake Tana", False),
        # Small talk asks for no new name: nothing to wait for.
        ("Greeting", "Greeting", "Thanks!", False),
    ],
)
async def test_a_retitle_sends_the_new_title_not_the_first_turns(
    chat_title: str, noted: str | None, message: str, waits: bool
) -> None:
    from app.modules.chat.title_event import announce_title
    from app.modules.chat.transport import stream_pipeline

    redis = _redis()
    await announce_title(redis, _CHAT, "Greeting")
    if noted is not None:
        await title_placeholder.remember_placeholder(redis, _CHAT, noted)
    wait = await stream_pipeline._title_wait(
        redis, _turn(run_title=False, chat_title=chat_title, message=message), "Here is a plan."
    )
    assert (wait is not None) is waits
    if waits:
        # The first turn's placeholder is not taken for the new title.
        assert await redis.get(f"chat_title_ready:{_CHAT}") is None


def test_a_turn_carries_its_chats_title_as_loaded() -> None:

    from app.modules.chat.turn_prep import prepare
    from app.modules.chat.turn_prep.persist import UserTurn
    from app.tests.modules.chat.chat_test_support import prompt_bundle

    turn = UserTurn(
        user_id=_USER,
        chat_id=_CHAT,
        message_id=UUID(int=8),
        content="What is the capital of Peru?",
        stored_content="What is the capital of Peru?",
        attachment_ids=[],
        has_image_attachment=False,
        model_alias=None,
        recent_messages=[],
        lesson_active=False,
        user=MagicMock(id=_USER, memory_enabled=True),
        chat=MagicMock(id=_CHAT, title="Greeting"),
        model="free-chat",
        prior_count=2,
    )
    bundle = prompt_bundle(lightweight=True, rich_context=False)
    ctx = prepare._stream_context(
        bundle, turn, Settings(), reserved_tokens=10, timing=None, persist=None
    )
    assert ctx.chat_title == "Greeting"


@pytest.mark.asyncio
@pytest.mark.parametrize("label", ["File", "Photo"])
async def test_generic_attachment_title_can_be_refined_unless_renamed(label: str) -> None:
    redis, chat_id = _redis(), uuid4()
    await _title(ChatTitle(label, fallback=True), redis=redis, chat_id=chat_id)
    assert await title_placeholder.placeholder_title(redis, chat_id) == label
    await title_placeholder.forget_placeholder(redis, chat_id)
    assert await title_placeholder.placeholder_title(redis, chat_id) is None


@pytest.mark.asyncio
async def test_skipping_small_talk_does_not_spend_retitle_attempts() -> None:
    redis = _redis()
    await title_placeholder.remember_placeholder(redis, _CHAT, "Greeting")
    ctx = _turn(run_title=False, chat_title="Greeting")
    ctx.user_message_content = "Thanks!"
    enqueue = AsyncMock()
    with patch_job_enqueue(enqueue):
        await post_turn.enqueue_post_turn_jobs(redis, Settings(), ctx, "You're welcome.")
    assert all(call.args[1] != "topic" for call in enqueue.await_args_list)
    assert await redis.hget(f"chat_title_placeholder:{_CHAT}", "tries") == "0"


@pytest.mark.asyncio
async def test_a_greeting_first_turn_queues_no_title_and_leaves_nothing_announced() -> None:
    """A "hi" names nothing: no topic job, and no title key for a wait to read (the wait
    answers from the chat's rows, ``service.get_chat_awaiting_title``)."""
    redis = _redis()
    ctx = _turn(run_title=True, chat_title=None)
    ctx.user_message_content = "hi"
    enqueue = AsyncMock()
    with (
        patch_job_enqueue(enqueue),
        patch.object(quota_service, "global_spend_exceeded", AsyncMock(return_value=False)),
    ):
        await post_turn.enqueue_post_turn_jobs(redis, Settings(), ctx, "Hi! What can I help with?")
    assert all(call.args[1] != "topic" for call in enqueue.await_args_list)
    assert await redis.get(f"chat_title_ready:{_CHAT}") is None


# ── a placeholder set after the next turn was saved ──────────────────────────


def _exchange(question: str, answer: str, answer_id: int) -> list[Message]:
    return [
        Message(role="user", content=question),
        Message(id=UUID(int=answer_id), role="assistant", content=answer),
    ]


_CAUGHT_UP = [
    *_exchange("Ayúdame con mi tarea", "¡Claro! ¿De qué materia?", 10),
    *_exchange("Explain photosynthesis", "Plants make sugar from light.", 11),
    *_exchange("Thanks!", "You're welcome!", 12),
]


def _answer_ids(rows: list[Message]) -> list[int]:
    return [answer.id.int for _, answer in title_turns.later_title_exchanges(rows)]


def test_the_exchanges_after_the_first_with_a_subject_newest_first() -> None:
    assert _answer_ids(_CAUGHT_UP) == [11]
    more = [*_CAUGHT_UP, *_exchange("And respiration?", "Cells burn sugar.", 14)]
    assert _answer_ids(more) == [14, 11]
    assert _answer_ids(_CAUGHT_UP[:2]) == []
    assert _answer_ids(_exchange("Hi!", "Hello!", 13)) == []


@pytest.mark.asyncio
async def test_a_late_placeholder_asks_for_as_many_exchanges_as_it_has_tries() -> None:
    """Two or more subjects saved before the note: one that names nothing again was the only
    ask, and the chat kept Greeting (review of #3201). The newest are asked, one per try."""
    redis = _redis()
    await title_placeholder.remember_placeholder(redis, _CHAT, "Greeting")
    rows = [*_CAUGHT_UP]
    for n in range(4):
        rows += _exchange(f"Explain topic {n}", f"Topic {n} is…", 30 + n)
    with (
        patch_job_enqueue() as enqueue,
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(
            conversation_history,
            "get_chat",
            AsyncMock(return_value=SimpleNamespace(title="Greeting")),
        ),
        patch.object(conversation_history, "recent_messages", AsyncMock(return_value=rows)),
    ):
        await title_turns.catch_up_placeholder(redis, _CHAT, _USER, locale=None)
    keys = [call.kwargs["dedupe_key"] for call in enqueue.await_args_list]
    assert keys == [
        title_placeholder.retitle_job_key(_CHAT, str(UUID(int=n))) for n in (33, 32, 31)
    ]
    assert len(keys) == title_placeholder.RETITLE_TRIES


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("noted", "chat_title", "asks"),
    [
        ("Greeting", "Greeting", True),
        (None, "Greeting", False),
        # Renamed since (the rename drops the note too), or already named by a later turn.
        ("Greeting", "Mi tarea", False),
    ],
)
async def test_a_late_placeholder_asks_for_the_turn_that_finished_before_it(
    noted: str | None, chat_title: str, asks: bool
) -> None:
    """ "Ayúdame con mi tarea", then "Explain photosynthesis" answered before the first job
    wrote Greeting: that turn read no note and asked for nothing, and the chat kept Greeting
    (review of #3201). The job's catch-up asks, under that turn's own key."""
    redis = _redis()
    if noted is not None:
        await title_placeholder.remember_placeholder(redis, _CHAT, noted)
    reads = AsyncMock(return_value=_CAUGHT_UP)
    with (
        patch_job_enqueue() as enqueue,
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(
            conversation_history,
            "get_chat",
            AsyncMock(return_value=SimpleNamespace(title=chat_title)),
        ),
        patch.object(conversation_history, "recent_messages", reads),
    ):
        await title_turns.catch_up_placeholder(redis, _CHAT, _USER, locale="es")
    if not asks:
        enqueue.assert_not_awaited()
        reads.assert_not_awaited()
        return
    enqueue.assert_awaited_once()
    args, kwargs = enqueue.await_args
    assert args[1] == "topic"
    assert args[2]["replaces"] == "Greeting"
    assert args[2]["user_message"] == "Explain photosynthesis"
    assert args[2]["locale"] == "es"
    assert kwargs["dedupe_key"] == title_placeholder.retitle_job_key(_CHAT, str(UUID(int=11)))


@pytest.mark.asyncio
async def test_a_late_placeholder_is_caught_up_by_the_first_title_job() -> None:
    from app.background import handlers

    redis = _redis()
    await title_placeholder.remember_placeholder(redis, _CHAT, "Greeting")
    rows = [
        Message(role="user", content="Ayúdame con mi tarea"),
        Message(role="assistant", content="Claro"),
        Message(role="user", content="Explain entropy"),
        Message(id=_ASSISTANT, role="assistant", content="Entropy measures..."),
    ]
    with (
        patch.object(handlers.chat_titles, "generate_chat_title", AsyncMock(return_value=True)),
        patch.object(handlers.quota_service, "spend_pause_reason", AsyncMock(return_value=None)),
        patch.object(handlers, "get_redis_client", return_value=redis),
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(
            conversation_history,
            "get_chat",
            AsyncMock(return_value=SimpleNamespace(title="Greeting")),
        ),
        patch.object(conversation_history, "recent_messages", AsyncMock(return_value=rows)),
        patch_job_enqueue() as enqueue,
    ):
        await handlers._handle_topic(Settings(), {"chat_id": str(_CHAT), "user_id": str(_USER)})
    enqueue.assert_awaited_once()
    assert enqueue.await_args is not None
    args, kwargs = enqueue.await_args
    assert args[2]["user_message"] == "Explain entropy"
    assert args[2]["replaces"] == "Greeting"
    assert kwargs["dedupe_key"] == title_placeholder.retitle_job_key(_CHAT, str(_ASSISTANT))


@pytest.mark.asyncio
async def test_a_failed_catch_up_never_fails_the_title_job() -> None:
    redis = _redis()
    await title_placeholder.remember_placeholder(redis, _CHAT, "Greeting")
    with (
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(
            conversation_history,
            "recent_messages",
            AsyncMock(side_effect=RuntimeError("db down")),
        ),
    ):
        await title_turns.catch_up_placeholder(redis, _CHAT, _USER, locale=None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("replaces", "catches_up"), [(None, True), ("Greeting", False)])
async def test_the_first_title_job_catches_up_and_a_retitle_does_not(
    replaces: str | None, catches_up: bool
) -> None:
    from app.background import handlers

    payload = {
        "chat_id": str(_CHAT),
        "user_id": str(_USER),
        "user_message": "Ayúdame con mi tarea",
        "assistant_message": "¡Claro!",
        "locale": "es",
    }
    if replaces is not None:
        payload["replaces"] = replaces
    catch_up = AsyncMock()
    with (
        patch.object(handlers.chat_titles, "generate_chat_title", AsyncMock(return_value=True)),
        patch.object(handlers.chat_title_turns, "catch_up_placeholder", catch_up),
        patch.object(handlers.quota_service, "spend_pause_reason", AsyncMock(return_value=None)),
        patch.object(handlers, "get_redis_client", return_value=_redis()),
    ):
        await handlers._handle_topic(Settings(), payload)
    assert catch_up.await_count == (1 if catches_up else 0)
    if catches_up:
        assert catch_up.await_args is not None
        assert catch_up.await_args.kwargs["locale"] == "es"


# ── a line answered again ────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("chat_title", "before", "names"),
    [
        # "hi", then a question stopped before its reply, then Regenerate.
        (None, _exchange("hi", "Hello!", 20), True),
        (None, [*_exchange("Explain entropy", "Disorder.", 21)], False),
        ("Entropy", _exchange("hi", "Hello!", 22), False),
    ],
)
async def test_a_regenerated_line_names_the_chat_as_its_first_answer_would(
    chat_title: str | None, before: list[Message], names: bool
) -> None:
    from app.modules.chat.transport import stream_entry
    from app.modules.chat.turn_load import RegenerateTurn

    line = Message(role="user", content="Explain photosynthesis")
    turn = RegenerateTurn(
        user=make_user(id=_USER),
        chat=SimpleNamespace(title=chat_title),  # type: ignore[arg-type]
        model="free-chat",
        content=line.content,
        prior_count=len(before) + 1,
        turn_mode=SimpleNamespace(),  # type: ignore[arg-type]
        backup=None,
        omit_message_ids=None,
        recent=[*before, line],
    )
    built = SimpleNamespace(prompt_messages=[])
    made = SimpleNamespace(cooling_models=None)
    with (
        patch.object(stream_entry, "build_stream_prompt_context", AsyncMock(return_value=built)),
        patch.object(stream_entry, "stream_context_from_bundle", return_value=made) as context,
    ):
        await stream_entry._regenerate_context(
            _redis(),
            Settings(),
            SimpleNamespace(reserved_tokens=10),  # type: ignore[arg-type]
            turn,
            MagicMock(),
            user_id=_USER,
            chat_id=_CHAT,
            model="free-chat",
            image_ids=[],
            search_budget=MagicMock(),
            on_status=None,
            client_timezone=None,
            client_location=None,
            client_latitude=None,
            client_longitude=None,
        )
    assert context.call_args is not None
    assert context.call_args.kwargs["run_title"] is names
