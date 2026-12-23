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
@pytest.mark.parametrize(
    ("words", "stored"),
    [
        ("Can you help me with this?\n[File: notes.pdf]", "File"),
        ("Solve 2x + 3 = 7\n[File: notes.pdf]", "Solve 2x + 3 = 7"),
        ("Can you help me with this?", "Can you help me with this"),
    ],
)
async def test_a_refused_name_for_a_file_is_the_placeholder_a_later_turn_names(
    words: str, stored: str
) -> None:
    """The model's name refused, a photo's caption ("Can you help me with this?") named the
    chat for good (review of #3201): beside a file the placeholder stands in, and a later
    turn with a subject names it. Words alone still name the chat."""
    redis, chat_id = _redis(), uuid4()
    set_title = AsyncMock(return_value=True)
    with (
        patch.object(titles, "SessionLocal", side_effect=lambda: FakeSessionCM(AsyncMock())),
        patch.object(
            titles, "generate_title", AsyncMock(return_value=titles.fallback_title(words))
        ),
        patch("app.modules.conversation.chats_repository.set_title_if_empty", set_title),
    ):
        applied = await titles.generate_chat_title(
            Settings(), chat_id, words, "Sure, it covers…", user_id=_USER, redis=redis
        )
    assert applied is True
    assert set_title.await_args is not None and set_title.await_args.args[2] == stored
    assert await redis.get(f"chat_title_ready:{chat_id}") == stored
    noted = stored if stored == "File" else None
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
async def test_a_rename_to_the_placeholders_own_words_wins_over_the_later_title() -> None:
    """Renamed "Greeting" by the user while the model wrote: the compare-and-swap still
    matched, and the job's title replaced the user's (review of #3201)."""
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")

    async def renamed(*_args: Any, **_kwargs: Any) -> ChatTitle:
        await title_placeholder.forget_placeholder(redis, chat_id)  # what a rename does
        return ChatTitle("Fishing company on Lake Tana")

    replace = AsyncMock(return_value=True)
    with (
        patch.object(titles, "SessionLocal", side_effect=lambda: FakeSessionCM(AsyncMock())),
        patch.object(titles, "generate_title", side_effect=renamed),
        patch("app.modules.conversation.chats_repository.replace_title", replace),
    ):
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
    replace.assert_not_awaited()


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
        # A full recent window of greetings hides an older subject on a cached chat.
        (True, None, "Greeting", False, (f"topic:{_CHAT}:retitle:{_ASSISTANT}", "Greeting")),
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
        turn = _turn(run_title=run_title, chat_title=chat_title)
        if run_title and noted:
            turn.prior_count = 22
        await post_turn.enqueue_post_turn_jobs(redis, Settings(), turn, "Here is a plan.")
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
        (None, "Greeting", "Explain entropy", True),
        (None, None, "Explain entropy", False),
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
    chat_title: str | None, noted: str | None, message: str, waits: bool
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


@pytest.mark.asyncio
async def test_a_cached_chat_past_the_greeting_window_waits_for_the_replacement() -> None:
    from app.modules.chat.title_event import announce_title
    from app.modules.chat.transport import stream_pipeline

    redis = _redis()
    await announce_title(redis, _CHAT, "Greeting")
    await title_placeholder.remember_placeholder(redis, _CHAT, "Greeting")
    wait = await stream_pipeline.title_wait_for_exchange(
        redis, _CHAT, None, True, "Explain entropy"
    )
    assert wait is not None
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


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [0, 1, 80])
async def test_catch_up_keeps_a_subject_when_the_first_is_on_an_older_page(extra: int) -> None:
    rows = [*_CAUGHT_UP[:2]]
    for i in range(20 + extra):
        rows.extend(_exchange("Hi!", "Hello!", 100 + i))
    rows.extend(_CAUGHT_UP[2:4])
    if extra == 1:
        rows.append(Message(role="user", content="unfinished"))

    async def older(_session: Any, _chat: UUID, row: Message, *, limit: int) -> list[Message]:
        index = rows.index(row)
        return rows[max(0, index - limit) : index]

    with (
        patch.object(conversation_history, "recent_messages", AsyncMock(return_value=rows[-40:])),
        patch.object(conversation_history, "messages_before", side_effect=older),
    ):
        assert await title_turns._catch_up_exchange(AsyncMock(), _CHAT, None) == tuple(
            _CAUGHT_UP[2:4]
        )
        assert await title_turns._catch_up_exchange(AsyncMock(), _CHAT, str(UUID(int=11))) is None


@pytest.mark.asyncio
async def test_terminal_image_tool_promises_the_title_before_finalizing() -> None:
    from app.modules.chat.transport import stream_pipeline
    from app.modules.chat.turn_outcome import TurnOutcome

    ctx = _turn(run_title=True, chat_title=None, message="Draw a cat")
    ctx.terminal_image_content = "Cat"
    outcome = TurnOutcome()
    with (
        patch.object(stream_pipeline, "refund_turn_quota", AsyncMock()),
        patch.object(stream_pipeline, "await_user_message_persist", AsyncMock()),
        patch.object(stream_pipeline, "finalize_terminal_image_turn", AsyncMock()),
    ):
        await stream_pipeline._finish_terminal_image_turn(
            MagicMock(), _redis(), Settings(), ctx, outcome=outcome, resources=None
        )
    assert outcome.title_wait is not None


def _four_later() -> list[Message]:
    rows = [*_CAUGHT_UP]
    for n in range(4):
        rows += _exchange(f"Explain topic {n}", f"Topic {n} is…", 30 + n)
    return rows


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("before", "asked"),
    [(None, 33), (str(UUID(int=33)), 32), (str(UUID(int=30)), 11), (str(UUID(int=11)), None)],
)
async def test_a_late_placeholder_asks_for_one_exchange_newest_first(
    before: str | None, asked: int | None
) -> None:
    """Two or more subjects saved before the note: one that names nothing again was the only
    ask, and the chat kept Greeting; asking them all at once raced, an older one could win and
    each was paid for (reviews of #3201). The newest is asked; one that names nothing asks the
    next older one, until none is left."""
    redis = _redis()
    await title_placeholder.remember_placeholder(redis, _CHAT, "Greeting")
    with (
        patch_job_enqueue() as enqueue,
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(
            conversation_history,
            "get_chat",
            AsyncMock(return_value=SimpleNamespace(title="Greeting")),
        ),
        patch.object(
            conversation_history, "recent_messages", AsyncMock(return_value=_four_later())
        ),
    ):
        await title_turns.catch_up_placeholder(redis, _CHAT, _USER, locale=None, before=before)
    if asked is None:
        enqueue.assert_not_awaited()
        return
    enqueue.assert_awaited_once()
    assert enqueue.await_args is not None
    args, kwargs = enqueue.await_args
    assert kwargs["dedupe_key"] == title_placeholder.retitle_job_key(_CHAT, str(UUID(int=asked)))
    assert args[2]["turn"] == str(UUID(int=asked))
    assert args[2]["catch_up"] == "1"


@pytest.mark.asyncio
async def test_a_catch_up_stops_at_an_exchange_its_own_turn_asked() -> None:
    """The newest exchange asked by its own turn owns the name: an older one asked beside
    it could win the race (review of #3201)."""
    redis = _redis()
    await title_placeholder.remember_placeholder(redis, _CHAT, "Greeting")
    assert await title_placeholder.claim_ask(redis, _CHAT, str(UUID(int=33)))
    with (
        patch_job_enqueue() as enqueue,
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(
            conversation_history,
            "get_chat",
            AsyncMock(return_value=SimpleNamespace(title="Greeting")),
        ),
        patch.object(
            conversation_history, "recent_messages", AsyncMock(return_value=_four_later())
        ),
    ):
        await title_turns.catch_up_placeholder(redis, _CHAT, _USER, locale=None)
    enqueue.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("catch_up", "applied", "asks_next"),
    [("1", False, True), ("1", True, False), (None, False, False)],
)
async def test_only_a_catch_up_that_named_nothing_asks_the_next_older_exchange(
    catch_up: str | None, applied: bool, asks_next: bool
) -> None:
    """The first naming ends the catch-up; a turn's own retitle never starts one."""
    from app.background import handlers
    from app.core.jobs import JobSkipped

    payload = {
        "chat_id": str(_CHAT),
        "user_id": str(_USER),
        "user_message": "Explain topic 3",
        "assistant_message": "Topic 3 is…",
        "replaces": "Greeting",
        "turn": str(UUID(int=33)),
    }
    if catch_up is not None:
        payload["catch_up"] = catch_up
    catch_up_placeholder = AsyncMock()
    with (
        patch.object(handlers.chat_titles, "generate_chat_title", AsyncMock(return_value=applied)),
        patch.object(handlers.chat_title_turns, "catch_up_placeholder", catch_up_placeholder),
        patch.object(handlers.quota_service, "spend_pause_reason", AsyncMock(return_value=None)),
        patch.object(handlers, "get_redis_client", return_value=_redis()),
    ):
        if applied:
            await handlers._handle_topic(Settings(), payload)
        else:
            with pytest.raises(JobSkipped):
                await handlers._handle_topic(Settings(), payload)
    if not asks_next:
        catch_up_placeholder.assert_not_awaited()
        return
    catch_up_placeholder.assert_awaited_once()
    assert catch_up_placeholder.await_args is not None
    assert catch_up_placeholder.await_args.kwargs["before"] == str(UUID(int=33))


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [False, True])
async def test_an_exchange_is_asked_for_its_title_once(retry: bool) -> None:
    """The turn's own retitle and the catch-up for the same answer were two model calls and
    two tries (review of #3201): the second ask finds the exchange claimed."""
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")
    generate = AsyncMock(side_effect=[None, _SMALL_TALK] if retry else [_SMALL_TALK])
    with patch.object(titles, "generate_title", generate):
        for _ in range(3 if retry else 2):
            await titles.generate_chat_title(
                Settings(),
                chat_id,
                "Explain entropy",
                "Entropy measures…",
                user_id=_USER,
                redis=redis,
                replaces="Greeting",
                turn="answer-1",
            )
    assert generate.await_count == (2 if retry else 1)
    assert await redis.hget(f"chat_title_placeholder:{chat_id}", "tries") == "1"


@pytest.mark.asyncio
async def test_a_claim_on_a_note_without_its_title_leaves_nothing_behind() -> None:
    redis, chat_id = _redis(), uuid4()
    assert await title_placeholder.claim_ask(redis, chat_id, "answer-1") is False
    await redis.hset(f"chat_title_placeholder:{chat_id}", "tries", 0)
    assert await title_placeholder.claim_ask(redis, chat_id, "answer-1") is False
    assert await redis.exists(f"chat_title_placeholder:{chat_id}") == 0


@pytest.mark.asyncio
async def test_a_try_counted_as_the_note_is_forgotten_leaves_nothing_behind() -> None:
    """The note went between the try's read and its count (another job named the chat): the
    count wrote a key with no title and no expiry (review of #3201)."""
    redis, chat_id = _redis(), uuid4()
    await title_placeholder.remember_placeholder(redis, chat_id, "Greeting")
    hincrby = redis.hincrby

    async def forgotten_first(key: str, field: str, amount: int) -> int:
        await redis.delete(key)
        return await hincrby(key, field, amount)

    with patch.object(redis, "hincrby", side_effect=forgotten_first):
        await title_placeholder.count_try(redis, chat_id)
    assert await redis.exists(f"chat_title_placeholder:{chat_id}") == 0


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
async def test_a_failed_catch_up_never_fails_the_title_job() -> None:
    redis = _redis()
    await title_placeholder.remember_placeholder(redis, _CHAT, "Greeting")
    with (
        patch.object(title_turns, "SessionLocal", FakeSessionCM()),
        patch.object(
            conversation_history,
            "get_chat",
            AsyncMock(return_value=SimpleNamespace(title="Greeting")),
        ),
        patch.object(
            conversation_history, "recent_messages", AsyncMock(side_effect=RuntimeError("db down"))
        ) as read,
    ):
        assert await title_turns.catch_up_placeholder(redis, _CHAT, _USER, locale=None) is False
        read.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(("pending", "renamed"), [(True, False), (False, False), (False, True)])
async def test_only_the_final_title_wakes_a_wait_when_a_later_exchange_exists(
    pending: bool,
    renamed: bool,
) -> None:
    from app.background import handlers

    redis = _redis()
    payload = {
        "chat_id": str(_CHAT),
        "user_id": str(_USER),
        "user_message": "Ayúdame con mi tarea",
        "assistant_message": "¡Claro!",
        "locale": "es",
    }

    async def while_waiting(*args: Any, **kwargs: Any) -> bool:
        if renamed:
            await title_placeholder.forget_placeholder(redis, _CHAT)
        return pending

    catch_up = AsyncMock(side_effect=while_waiting)
    with (
        patch.object(titles, "SessionLocal", side_effect=lambda: FakeSessionCM(AsyncMock())),
        patch.object(titles, "generate_title", AsyncMock(return_value=_SMALL_TALK)),
        patch(
            "app.modules.conversation.chats_repository.set_title_if_empty",
            AsyncMock(return_value=True),
        ),
        patch.object(handlers.chat_title_turns, "catch_up_placeholder", catch_up),
        patch.object(handlers.quota_service, "spend_pause_reason", AsyncMock(return_value=None)),
        patch.object(handlers, "get_redis_client", return_value=redis),
    ):
        await handlers._handle_topic(Settings(), payload)
    catch_up.assert_awaited_once_with(redis, _CHAT, _USER, locale="es")
    key = f"chat_title_ready:{_CHAT}"
    assert await redis.get(key) == (None if pending or renamed else "Greeting")
    if pending:
        await _title(ChatTitle("Entropy"), redis=redis, chat_id=_CHAT, replaces="Greeting")
        assert await redis.get(key) == "Entropy"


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
