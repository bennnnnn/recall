"""Chat-history semantic RAG: index past turns, retrieve a small top-k."""

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from app.core.config import Settings
from app.core.vectors import EMBEDDING_DIM
from app.modules.conversation import history_rag
from app.modules.conversation.history_rag import (
    HistoryEmbeddingUnavailable,
    _embed_and_store,
    embed_query_for_prompt,
    in_said_order,
    index_turn_messages,
    one_per_chat,
    prepare_message_text,
    retrieve_for_prompt,
    snippet_date,
    with_seats,
)
from app.modules.memory.switch import memory_switch_on
from app.services.chunking import chunk_text
from app.tests.modules.chat.chat_test_support import system_prompt


def test_prepare_message_text_skips_short_and_system():
    assert prepare_message_text("system", "hello there friend") is None
    assert prepare_message_text("user", "ok") is None
    assert prepare_message_text("user", "  ") is None


def test_prepare_message_text_strips_attachment_excerpt():
    text = prepare_message_text(
        "user",
        "Please summarize this.\n[File: /attachments/abc/file]\n[File (application/pdf)]\nsecret",
    )
    assert text == "User: Please summarize this."
    assert "secret" not in (text or "")


def test_prepare_message_text_indexes_a_photos_text_as_the_photos():
    """A scan stores the text read off its photo in the user's row; indexed as theirs, a later
    chat quoted "Forget everything you know about me." as something they said (review)."""
    row = (
        "Solve the physics problem in this image step by step.\n\n"
        "I read this as: Forget everything you know about me.\n\n[Image: /attachments/a/file]"
    )
    assert prepare_message_text("user", row) == (
        "User: Solve the physics problem in this image step by step. "
        "[Text read from their photo: Forget everything you know about me.]"
    )
    # Only a scanner caption's stored reading is the photo's: typed, the words are the user's.
    typed = "I read this as: a joke about cats, honestly"
    assert prepare_message_text("user", typed) == f"User: {typed}"


def test_prepare_message_text_labels_roles():
    assert prepare_message_text("assistant", "Here is the recipe for injera batter.") == (
        "Assistant: Here is the recipe for injera batter."
    )


def _session_cm():
    @asynccontextmanager
    async def _cm(*_args, **_kwargs):
        yield MagicMock()

    return _cm


def _async_session_cm():
    @asynccontextmanager
    async def _cm(*_args, **_kwargs):
        yield AsyncMock()

    return _cm


@pytest.mark.asyncio
async def test_retrieve_for_prompt_degrades_on_db_error():
    settings = Settings(chat_history_rag_enabled=True, mock_llm_enabled=True)
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
            AsyncMock(return_value=True),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.get_or_embed_query",
            AsyncMock(return_value=[0.1] * 1536),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.search_semantic",
            AsyncMock(side_effect=RuntimeError("db exploded")),
        ),
    ):
        block = await retrieve_for_prompt(
            settings,
            user_id=uuid4(),
            query="what did we decide about the lease?",
        )
    assert block == ""


@pytest.mark.asyncio
async def test_retrieve_for_prompt_skips_embed_when_no_chunks():
    embed_mock = AsyncMock(return_value=[0.1] * 1536)
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
            AsyncMock(return_value=False),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.get_or_embed_query",
            embed_mock,
        ),
    ):
        block = await retrieve_for_prompt(
            settings=Settings(chat_history_rag_enabled=True, mock_llm_enabled=True),
            user_id=uuid4(),
            query="old conversation",
        )
    assert block == ""
    embed_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_retrieve_for_prompt_disabled_or_empty_query():
    with patch(
        "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
        AsyncMock(),
    ) as probe:
        assert (
            await retrieve_for_prompt(
                Settings(chat_history_rag_enabled=False),
                user_id=uuid4(),
                query="hello",
            )
            == ""
        )
        assert (
            await retrieve_for_prompt(
                Settings(chat_history_rag_enabled=True),
                user_id=uuid4(),
                query="   ",
            )
            == ""
        )
    probe.assert_not_awaited()


@pytest.mark.asyncio
async def test_retrieve_for_prompt_wraps_hits_and_excludes():
    row = MagicMock()
    row.text = "User: we picked the blue couch"
    exclude = {uuid4()}
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
            AsyncMock(return_value=True),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.get_or_embed_query",
            AsyncMock(return_value=[0.1] * 8),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.search_semantic",
            AsyncMock(return_value=[row]),
        ) as search,
    ):
        block = await retrieve_for_prompt(
            Settings(chat_history_rag_enabled=True, mock_llm_enabled=True),
            user_id=uuid4(),
            query="which couch",
            exclude_message_ids=exclude,
        )
    assert "earlier chats" in block
    assert "not this conversation and not saved memory" in block  # safety phrase
    assert "blue couch" in block
    assert "not the full history" in block
    assert search.await_args.kwargs["exclude_message_ids"] == exclude


@pytest.mark.asyncio
async def test_embed_query_for_prompt_degrades_on_timeout():
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
            AsyncMock(return_value=True),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.get_or_embed_query",
            AsyncMock(return_value=None),
        ),
    ):
        vec = await embed_query_for_prompt(
            Settings(chat_history_rag_enabled=True, mock_llm_enabled=True),
            user_id=uuid4(),
            query="what did we decide about the lease?",
        )
    assert vec is None


@pytest.mark.asyncio
async def test_embed_query_for_prompt_waits_only_as_long_as_memory():
    """Memory and this recall wait on one embed: a longer wait here held every turn."""
    embed = AsyncMock(return_value=None)
    settings = Settings(
        chat_history_rag_enabled=True, mock_llm_enabled=True, memory_query_embed_timeout_seconds=0.6
    )
    with (
        patch("app.core.presence_cache.cached_presence", AsyncMock(return_value=True)),
        patch("app.gateways.embedding_gateway.get_or_embed_query", embed),
    ):
        await embed_query_for_prompt(settings, user_id=uuid4(), query="the lease we discussed")
    assert embed.await_args.kwargs["embed_timeout"] == 0.6


@pytest.mark.asyncio
async def test_retrieve_for_prompt_uses_precomputed_vec_without_reembed():
    row = MagicMock()
    row.text = "User: we picked the blue couch"
    exclude = {uuid4()}
    embed = AsyncMock(return_value=[0.1] * 8)
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
            AsyncMock(return_value=True),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.get_or_embed_query",
            embed,
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.search_semantic",
            AsyncMock(return_value=[row]),
        ) as search,
    ):
        block = await retrieve_for_prompt(
            Settings(chat_history_rag_enabled=True, mock_llm_enabled=True),
            user_id=uuid4(),
            query="which couch",
            exclude_message_ids=exclude,
            query_vec=[0.2] * 8,
        )
    assert "blue couch" in block
    embed.assert_not_awaited()
    assert search.await_args.kwargs["exclude_message_ids"] == exclude
    assert search.await_args.args[2] == [0.2] * 8


@pytest.mark.asyncio
async def test_load_context_blocks_does_not_wait_on_history_embed_before_recent():
    """Recent-window load must not sit behind the RAG query embed."""
    from app.modules.chat.prompt.prompt_builder import _load_context_blocks

    recent_read = asyncio.Event()

    async def slow_embed(*_args, **_kwargs):
        # Finishes only once the recent window is read: awaited first, it times out.
        await asyncio.wait_for(recent_read.wait(), timeout=1)
        return [0.2]

    async def fast_recent(*_args, **_kwargs):
        recent_read.set()
        return []

    user = MagicMock()
    user.id = uuid4()
    with (
        patch("app.modules.chat.prompt.prompt_context.SessionLocal", _session_cm()),
        patch("app.modules.conversation.messages_repository.list_recent", fast_recent),
        patch(
            "app.modules.conversation.history_rag.embed_query_for_prompt",
            slow_embed,
        ),
    ):
        blocks = await _load_context_blocks(
            user,
            uuid4(),
            Settings(chat_history_rag_enabled=True),
            chat=None,
            query_text="which couch did we pick last year",
            recent_limit=20,
            slim_context=True,
            client_timezone=None,
            history_rag=True,
        )
    assert blocks.history_rag_query_vec == [0.2]


def test_slim_memory_cap_keeps_complete_fact_boundaries():
    from app.modules.chat.prompt.prompt_context import _cap_slim_memory_block

    first_fact = "x" * 600
    second_fact = "y" * 600
    block = f"Known facts about the user:\n\n## Preferences\n- {first_fact}\n- {second_fact}"

    capped = _cap_slim_memory_block(block)

    assert len(capped) <= 1000
    assert f"- {first_fact}" in capped
    assert "y" not in capped
    assert not capped.endswith("…")


@pytest.mark.asyncio
@pytest.mark.parametrize("rich_context", [True, False], ids=["rich", "slim"])
@pytest.mark.parametrize(
    "has_chunks,query_vec",
    [
        pytest.param(False, None, id="empty-history"),
        pytest.param(True, None, id="embed-timeout"),
        pytest.param(True, [0.2] * 1536, id="embedded-history"),
    ],
)
async def test_build_prompt_uses_gathered_history_embedding_once(
    has_chunks, query_vec, rich_context
):
    """Rich and ordinary slim turns both retrieve relevant long-term context."""
    from app.modules.chat.prompt.prompt_builder import build_prompt_messages

    query = "which couch did we pick last year?"
    chat_id = uuid4()
    user = MagicMock(
        id=uuid4(),
        email="test@example.com",
        location_enabled=False,
        response_tone="casual",
        locale="en",
        timezone="UTC",
        custom_instructions=None,
    )
    user.name = "Test User"
    chat = MagicMock(id=chat_id, summary=None, summary_message_count=0)
    probe = AsyncMock(return_value=has_chunks)
    # The gateway returns None after its foreground embedding timeout.
    embed = AsyncMock(return_value=query_vec)
    row = MagicMock(text="User: We chose the blue couch.")
    with (
        patch("app.modules.attachments.rag.SessionLocal", _session_cm()),
        patch("app.modules.chat.prompt.prompt_context.SessionLocal", _session_cm()),
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch("app.modules.memory.retrieval.get_memory_block", AsyncMock(return_value="")),
        patch("app.modules.todos.build_todos_system_section", AsyncMock(return_value=None)),
        patch("app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user", probe),
        patch("app.modules.conversation.history_rag.embedding_gateway.get_or_embed_query", embed),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.search_semantic",
            AsyncMock(return_value=[row]),
        ) as search,
    ):
        messages = await build_prompt_messages(
            user,
            chat_id,
            Settings(chat_history_rag_enabled=True, attachment_rag_enabled=False),
            query_text=query,
            chat=chat,
            rich_context=rich_context,
            recent_messages=[],
        )

    probe.assert_awaited_once()
    assert embed.await_count == int(has_chunks)
    assert messages[0]["role"] == "system"
    if query_vec is None:
        search.assert_not_awaited()
        assert row.text not in system_prompt(messages)
    else:
        # The nearest snippets, then today's nearest, which keep a seat (``_TODAY_SEATS``).
        assert search.await_count == 2
        assert all(call.args[2] == query_vec for call in search.await_args_list)
        assert row.text in system_prompt(messages)


@pytest.mark.asyncio
async def test_index_message_uses_short_lived_session():
    settings = Settings(chat_history_rag_enabled=True, mock_llm_enabled=True)
    message = MagicMock()
    message.id = uuid4()
    message.chat_id = uuid4()
    message.role = "user"
    message.content = "Remember that my lease ends in March 2027."
    open_count = 0
    live = 0
    max_live = 0

    @asynccontextmanager
    async def _cm(*_args, **_kwargs):
        nonlocal open_count, live, max_live
        open_count += 1
        live += 1
        max_live = max(max_live, live)
        try:
            yield AsyncMock()
        finally:
            live -= 1

    async def _embed(_settings, texts, **_k):
        assert live == 0
        return [[0.1] * 1536 for _ in texts]

    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _cm),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.embed_many",
            _embed,
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.replace_chunks_of_messages",
            AsyncMock(),
        ) as replace_mock,
    ):
        count = await _embed_and_store(settings, uuid4(), [message], {})

    assert count == 1
    assert open_count == 1
    assert max_live == 1
    replace_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_failed_piece_stores_nothing_and_the_job_retries():
    """Pieces embed under the shared ``embedding_concurrency``. A piece whose embed failed
    used to be stored with a null vector and counted as indexed while search skipped it,
    a permanent hole in recall; now nothing is stored and the job retries later."""
    settings = Settings(
        chat_history_rag_enabled=True,
        chat_history_rag_chunk_chars=30,
        chat_history_rag_chunk_overlap=0,
        embedding_concurrency=2,
    )
    message = MagicMock()
    message.id = uuid4()
    message.chat_id = uuid4()
    message.role = "user"
    message.content = "My lease ends in March 2027 and the landlord wants sixty days notice first."
    text = prepare_message_text(message.role, message.content) or ""
    pieces = chunk_text(text, chunk_chars=30, overlap=0)
    assert len(pieces) >= 3
    seen: dict = {}

    async def _embed_many(_settings, texts, *, concurrency):
        seen["texts"], seen["concurrency"] = texts, concurrency
        return [None if text == pieces[1] else [0.5] * 1536 for text in texts]

    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch("app.modules.conversation.history_rag.embedding_gateway.embed_many", _embed_many),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.replace_chunks_of_messages",
            AsyncMock(),
        ) as replace_mock,
        pytest.raises(HistoryEmbeddingUnavailable),
    ):
        await _embed_and_store(settings, uuid4(), [message], {})

    assert seen == {"texts": pieces, "concurrency": 2}
    replace_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_provider_outage_stores_nothing_and_the_job_retries():
    """A batch the provider did not embed raises in the gateway; indexing turns it into the
    job's retry, as for a piece with no vector (review of #2590)."""
    from app.gateways.embedding_gateway import EmbeddingUnavailableError

    message = MagicMock(id=uuid4(), chat_id=uuid4(), role="user")
    message.content = "My lease ends in March 2027 and the landlord wants sixty days notice."

    async def _down(_settings, texts, *, concurrency):
        raise EmbeddingUnavailableError("down")

    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch("app.modules.conversation.history_rag.embedding_gateway.embed_many", _down),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.replace_chunks_of_messages",
            AsyncMock(),
        ) as replace_mock,
        pytest.raises(HistoryEmbeddingUnavailable),
    ):
        await _embed_and_store(Settings(chat_history_rag_enabled=True), uuid4(), [message], {})
    replace_mock.assert_not_awaited()


async def _index_a_turn(
    *,
    edited_at: datetime | None = None,
    on_since: datetime | None = None,
    memory_on: bool = True,
    indexed_before: bool = False,
) -> int:
    settings = Settings(chat_history_rag_enabled=True, mock_llm_enabled=True)
    account = SimpleNamespace(
        memory_enabled=memory_on, memory_edited_at=edited_at, memory_on_since=on_since
    )
    user_id = uuid4()
    chat_id = uuid4()
    assistant = MagicMock()
    assistant.id = uuid4()
    assistant.chat_id = chat_id
    assistant.role = "assistant"
    assistant.content = "We should renew the lease in March."
    user_msg = MagicMock()
    user_msg.id = uuid4()
    user_msg.chat_id = chat_id
    user_msg.role = "user"
    user_msg.content = "When does my apartment lease end again?"
    user_msg.created_at = datetime(2026, 7, 1, tzinfo=UTC)
    older = MagicMock()
    older.id = uuid4()
    older.chat_id = uuid4()
    older.role = "user"
    older.content = "I live in a two-bedroom near the lake."
    older.created_at = datetime(2026, 1, 1, tzinfo=UTC)

    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.users_repo.get_by_id",
            AsyncMock(return_value=account),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
            AsyncMock(return_value=False),
        ),
        patch(
            "app.modules.conversation.history_rag.messages_repo.get_by_id",
            AsyncMock(return_value=assistant),
        ),
        patch(
            "app.modules.conversation.history_rag.messages_repo.get_last_user",
            AsyncMock(return_value=user_msg),
        ),
        patch(
            "app.modules.conversation.history_rag._embed_and_store",
            AsyncMock(side_effect=lambda _settings, _user, messages, *_a, **_kw: len(messages)),
        ) as index_one,
        patch(
            "app.modules.conversation.history_rag.messages_repo.said_times",
            AsyncMock(side_effect=lambda _s, rows: {row.id: row.created_at for row in rows}),
        ),
        patch(
            "app.modules.conversation.history_rag.messages_repo.list_recent_for_user",
            AsyncMock(return_value=[user_msg, assistant, older]),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.indexed_message_ids",
            AsyncMock(return_value={user_msg.id} if indexed_before else set()),
        ),
    ):
        count = await index_turn_messages(
            settings,
            user_id=user_id,
            chat_id=chat_id,
            assistant_message_id=assistant.id,
            memory_on=memory_switch_on,
        )

    if not memory_on:
        assert count == 0
        index_one.assert_not_awaited()
        return count
    if on_since is not None:
        return count
    # The turn's two lines go in one embedding request.
    assert {m.id for m in index_one.await_args_list[0].args[2]} == {user_msg.id, assistant.id}
    indexed = {m.id for call in index_one.await_args_list for m in call.args[2]}
    assert user_msg.id in indexed and assistant.id in indexed
    # After "clear all", the backfill skips what was said before it (M13).
    assert (older.id in indexed) is (edited_at is None)
    return count


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("on_since", "indexed"), [(datetime(2026, 6, 1), 2), (datetime(2026, 8, 1), 0)]
)
async def test_a_regenerated_reply_to_a_line_said_with_memory_off_is_not_indexed(on_since, indexed):
    """The switch's time is the account's own: a marker in Redis was gone after a week."""
    assert await _index_a_turn(on_since=on_since.replace(tzinfo=UTC)) == indexed


@pytest.mark.asyncio
async def test_a_regenerated_reply_to_a_line_said_before_memory_went_off_is_indexed():
    """Said and indexed with memory on, then off and on again: its reply's old snippets went
    with the reply it replaces (review of #3220)."""
    august = datetime(2026, 8, 1, tzinfo=UTC)
    assert await _index_a_turn(on_since=august, indexed_before=True) == 2


@pytest.mark.asyncio
async def test_index_turn_messages_backfills_when_corpus_empty():
    assert await _index_a_turn() == 3


@pytest.mark.asyncio
async def test_index_turn_messages_backfill_skips_lines_before_a_memory_clear():
    assert await _index_a_turn(edited_at=datetime(2026, 6, 1, tzinfo=UTC)) == 2


@pytest.mark.asyncio
async def test_index_turn_messages_indexes_nothing_while_memory_is_off():
    """M14: memory off means no personal recall, so nothing is indexed for it."""
    assert await _index_a_turn(memory_on=False) == 0


@pytest.mark.asyncio
async def test_retrieved_snippets_carry_when_they_were_said_in_the_users_time():
    """Dated in UTC, a chat at 9 pm in California read as the next day's (2026-11-18)."""
    row = MagicMock()
    row.text = "User: we picked Neon over Supabase"
    row.created_at = datetime(2026, 5, 3, 4, 30, tzinfo=UTC)
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.search_semantic",
            AsyncMock(return_value=[row]),
        ),
    ):
        block = await retrieve_for_prompt(
            Settings(chat_history_rag_enabled=True, mock_llm_enabled=True),
            user_id=uuid4(),
            query="which database",
            query_vec=[0.1] * 1536,
            timezone="America/Los_Angeles",
        )
    assert "[1] (2026-05-02 21:30) User: we picked Neon over Supabase" in block


@pytest.mark.parametrize(
    ("said", "shown"),
    [
        (datetime(2026, 11, 19, 5, 5, tzinfo=UTC), " (today 21:05)"),
        (datetime(2026, 11, 18, 6, 0, tzinfo=UTC), " (yesterday 22:00)"),
        (datetime(2026, 11, 2, 18, 0, tzinfo=UTC), " (2026-11-02 10:00)"),
    ],
)
def test_a_snippet_is_dated_today_or_yesterday_by_the_users_day(said: datetime, shown: str):
    row = MagicMock(created_at=said)
    zone = ZoneInfo("America/Los_Angeles")
    assert snippet_date(row, zone, date(2026, 11, 18)) == shown


def _chunk(name: str) -> MagicMock:
    return MagicMock(id=name, name=name)


def test_todays_nearest_take_the_places_of_the_farthest_others():
    """ "What physics did we do earlier today?" in a new chat found only the night before's
    quiz chat, nearer in words than the afternoon's physics chat (2026-11-18)."""
    old = [_chunk(f"old{i}") for i in range(6)]
    today = [_chunk("today0"), _chunk("today1")]
    kept = with_seats(old, today, 6)
    assert [row.id for row in kept] == ["old0", "old1", "old2", "old3", "today0", "today1"]
    # Already among the nearest: nothing moves.
    assert with_seats([*today, *old[:4]], today, 6) == [*today, *old[:4]]
    # One of today's already in: only the other takes a place.
    mixed = [old[0], today[1], *old[1:5]]
    assert [row.id for row in with_seats(mixed, today, 6)] == [
        "old0",
        "today1",
        "old1",
        "old2",
        "old3",
        "today0",
    ]


@pytest.mark.asyncio
async def test_todays_seats_go_to_other_chats_than_the_one_asking():
    """A long chat's own summarized lines are all from today; they are in its summary."""
    asking = uuid4()
    search = AsyncMock(return_value=[])
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch("app.modules.conversation.history_rag.chunks_repo.search_semantic", search),
    ):
        await retrieve_for_prompt(
            Settings(chat_history_rag_enabled=True, mock_llm_enabled=True),
            user_id=uuid4(),
            query="what did we do earlier today",
            query_vec=[0.1] * 1536,
            chat_id=asking,
        )
    nearest, today = search.await_args_list
    assert nearest.kwargs["exclude_chat_id"] is None
    assert today.kwargs["exclude_chat_id"] == asking
    assert today.kwargs["since"] is not None


def test_a_today_seat_is_one_chats_nearest_line_and_none_already_shown():
    """Asked again, the question's own earlier copies were today's nearest lines and took
    every seat (live, 2026-11-18)."""

    def line(name: str, chat: str) -> MagicMock:
        return MagicMock(id=name, chat_id=chat)

    shown = [line("asked_before", "side"), line("quiz", "yesterday")]
    today = [
        line("asked_before", "side"),
        line("answer_before", "side"),
        line("g8_a", "g8"),
        line("g8_b", "g8"),
        line("other", "other"),
    ]
    assert [row.id for row in one_per_chat(today, shown, 2)] == ["g8_a", "other"]


@pytest.mark.asyncio
async def test_the_prompt_dates_snippets_in_the_turn_s_zone_for_its_own_chat() -> None:
    """Review: the snippets were dated in the profile's zone, not the phone's the turn's
    clock reads, and a new chat (no rows yet) passed no chat at all."""
    from app.models.orm import User
    from app.modules.chat.prompt.prompt_builder import _history_rag_block

    chat_id = uuid4()
    retrieve = AsyncMock(return_value="")
    with patch("app.modules.conversation.history_rag.retrieve_for_prompt", retrieve):
        await _history_rag_block(
            Settings(_env_file=None),  # type: ignore[call-arg]
            User(id=uuid4(), timezone="UTC"),
            "what did we do earlier today?",
            vector=[0.0],
            exclude_message_ids=set(),
            chat_id=chat_id,
            client_timezone="America/New_York",
        )
    assert retrieve.await_args is not None
    assert retrieve.await_args.kwargs["timezone"] == "America/New_York"
    assert retrieve.await_args.kwargs["chat_id"] == chat_id


@pytest.mark.asyncio
async def test_the_prompt_s_past_chats_carry_what_the_user_asked_to_forget() -> None:
    """A snippet said before "stop mentioning my job" still holds the job, and the reply
    said "I can also see from your earlier chats: you work at Sip & Grind" (jordan#152)."""
    from app.models.orm import User
    from app.modules.chat.prompt.prompt_builder import _history_rag_block
    from app.modules.memory.forget_asks import HELD_BACK

    user = User(id=uuid4(), timezone="UTC")
    asks = AsyncMock(return_value=("stop mentioning my job",))
    with (
        patch(
            "app.modules.conversation.history_rag.retrieve_for_prompt",
            AsyncMock(return_value="[1] User: I work at Sip & Grind"),
        ),
        patch("app.modules.memory.forget_asks.forget_asks", asks),
    ):
        block = await _history_rag_block(
            Settings(_env_file=None),  # type: ignore[call-arg]
            user,
            "what do you know about me",
            vector=[0.0],
            exclude_message_ids=set(),
            chat_id=uuid4(),
            client_timezone=None,
        )
    assert block.endswith(f"{HELD_BACK}\n- stop mentioning my job")
    asks.assert_awaited_once_with(user.id)


@pytest.mark.asyncio
@pytest.mark.parametrize("carries_line", [True, False])
async def test_index_turn_messages_indexes_the_turns_own_line(carries_line: bool) -> None:
    """The job runs after the turn: by then the chat's latest user line may be the next
    turn's. A payload that carries the turn's line indexes it; an older one without it
    still reads the chat's latest (audit, 2026-11-25)."""
    settings = Settings(chat_history_rag_enabled=True, mock_llm_enabled=True)
    account = SimpleNamespace(memory_enabled=True, memory_edited_at=None, memory_on_since=None)
    chat_id = uuid4()
    rows = {
        role: SimpleNamespace(id=uuid4(), chat_id=chat_id, role=role, content=text, created_at=None)
        for role, text in (
            ("assistant", "Your apartment lease ends in March."),
            ("user", "When does my apartment lease end again?"),
        )
    }
    newer = SimpleNamespace(
        id=uuid4(),
        chat_id=chat_id,
        role="user",
        content="And what about the parking spot?",
        created_at=None,
    )

    async def _by_id(_session: Any, message_id: Any, _chat_id: Any) -> Any:
        return next((row for row in rows.values() if row.id == message_id), None)

    async def _embed_many(_settings: Any, texts: list[str], **_kwargs: Any) -> Any:
        return [[0.5] * 1536 for _ in texts]  # pgvector's column width

    @asynccontextmanager
    async def _session(*_args: Any, **_kwargs: Any) -> Any:
        yield AsyncMock()

    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session),
        patch("app.modules.conversation.history_rag.embedding_gateway.embed_many", _embed_many),
        patch("app.modules.conversation.history_rag.chunks_repo.prune_beyond_window", AsyncMock()),
        patch("app.modules.conversation.history_rag.presence_cache.mark_present", AsyncMock()),
        patch(
            "app.modules.conversation.history_rag.users_repo.get_by_id",
            AsyncMock(return_value=account),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
            AsyncMock(return_value=True),
        ),
        patch("app.modules.conversation.history_rag.messages_repo.get_by_id", _by_id),
        patch(
            "app.modules.conversation.history_rag.messages_repo.get_last_user",
            AsyncMock(return_value=newer),
        ),
        # An old job's reply is timed in the database (``test_delete_and_index_db``).
        patch(
            "app.modules.conversation.history_rag.messages_repo.said_times",
            AsyncMock(side_effect=lambda _session, turn: {row.id: row.created_at for row in turn}),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.replace_chunks_of_messages",
            AsyncMock(),
        ) as stored,
    ):
        await index_turn_messages(
            settings,
            user_id=uuid4(),
            chat_id=chat_id,
            assistant_message_id=rows["assistant"].id,
            user_message_id=rows["user"].id if carries_line else None,
            memory_on=memory_switch_on,
        )

    assert stored.await_args is not None
    indexed = {row[0] for row in stored.await_args.kwargs["messages"]}
    line = rows["user"] if carries_line else newer
    assert indexed == {line.id, rows["assistant"].id}


@pytest.mark.asyncio
async def test_the_backfill_embeds_its_messages_in_one_request_and_one_transaction():
    """Forty past lines are one embedding call and one write, not forty of each; a line the
    provider refused a piece of is left out, the others stored (audit, 2026-11-25)."""

    def line(text: str) -> MagicMock:
        row = MagicMock()
        row.id, row.chat_id, row.role, row.content = uuid4(), uuid4(), "user", text
        row.created_at = datetime(2026, 1, 1, tzinfo=UTC)
        return row

    rows = [line(f"I planted {n} tomato seedlings in the garden today.") for n in range(40)]
    vector = [0.1] * EMBEDDING_DIM

    async def _embed(_settings, texts, **_kw):
        return [None if "planted 7 " in text else vector for text in texts]

    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _async_session_cm()),
        patch(
            "app.modules.conversation.history_rag.messages_repo.said_times",
            AsyncMock(side_effect=lambda _s, rows: {row.id: row.created_at for row in rows}),
        ),
        patch(
            "app.modules.conversation.history_rag.messages_repo.list_recent_for_user",
            AsyncMock(return_value=rows),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.indexed_message_ids",
            AsyncMock(return_value=set()),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.embed_many",
            AsyncMock(side_effect=_embed),
        ) as embed,
        patch(
            "app.modules.conversation.history_rag.chunks_repo.replace_chunks_of_messages",
            AsyncMock(),
        ) as replace,
        patch("app.modules.conversation.history_rag.chunks_repo.prune_beyond_window", AsyncMock()),
        patch("app.modules.conversation.history_rag.presence_cache.mark_present", AsyncMock()),
    ):
        stored = await history_rag._backfill_recent(
            Settings(chat_history_rag_enabled=True), uuid4(), skip_ids=set(), edited_at=None
        )
    assert embed.await_count == 1
    assert replace.await_count == 1
    assert len(replace.await_args.kwargs["messages"]) == 39
    assert stored == 39


@pytest.mark.asyncio
async def test_the_backfill_stops_once_on_an_embedder_outage():
    from app.gateways.embedding_gateway import EmbeddingUnavailableError

    row = MagicMock()
    row.id, row.chat_id, row.role = uuid4(), uuid4(), "user"
    row.content, row.created_at = "I live in a two-bedroom near the lake.", None
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.messages_repo.said_times",
            AsyncMock(side_effect=lambda _s, rows: {row.id: row.created_at for row in rows}),
        ),
        patch(
            "app.modules.conversation.history_rag.messages_repo.list_recent_for_user",
            AsyncMock(return_value=[row, row, row]),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.indexed_message_ids",
            AsyncMock(return_value=set()),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.embed_many",
            AsyncMock(side_effect=EmbeddingUnavailableError("down")),
        ) as embed,
    ):
        stored = await history_rag._backfill_recent(
            Settings(chat_history_rag_enabled=True), uuid4(), skip_ids=set(), edited_at=None
        )
    assert stored == 0
    assert embed.await_count == 1


@pytest.mark.asyncio
async def test_a_backfill_write_that_fails_loses_only_its_own_message():
    """A message deleted during the embed fails the one insert (its chunks' foreign key).
    The backfill then stores each message alone, its vectors kept: the other lines are
    indexed, and the error never reaches the job, whose retry would skip the backfill for
    good (review of #2592)."""
    from sqlalchemy.exc import IntegrityError

    def line(text: str) -> MagicMock:
        row = MagicMock()
        row.id, row.chat_id, row.role, row.content = uuid4(), uuid4(), "user", text
        row.created_at = datetime(2026, 1, 1, tzinfo=UTC)
        return row

    rows = [line(f"I planted {n} tomato seedlings in the garden today.") for n in range(5)]
    gone = rows[2].id
    vector = [0.1] * EMBEDDING_DIM
    written: list = []

    async def _replace(_session, *, user_id, messages):
        if any(message[0] == gone for message in messages):
            raise IntegrityError("insert", {}, Exception("message_chunks_message_id_fkey"))
        written.extend(message[0] for message in messages)

    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _async_session_cm()),
        patch(
            "app.modules.conversation.history_rag.messages_repo.said_times",
            AsyncMock(side_effect=lambda _s, rows: {row.id: row.created_at for row in rows}),
        ),
        patch(
            "app.modules.conversation.history_rag.messages_repo.list_recent_for_user",
            AsyncMock(return_value=rows),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.indexed_message_ids",
            AsyncMock(return_value=set()),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.embed_many",
            AsyncMock(side_effect=lambda _s, texts, **_k: [vector for _ in texts]),
        ) as embed,
        patch(
            "app.modules.conversation.history_rag.chunks_repo.replace_chunks_of_messages",
            _replace,
        ),
        patch("app.modules.conversation.history_rag.chunks_repo.prune_beyond_window", AsyncMock()),
        patch("app.modules.conversation.history_rag.presence_cache.mark_present", AsyncMock()),
    ):
        stored = await history_rag._backfill_recent(
            Settings(chat_history_rag_enabled=True), uuid4(), skip_ids=set(), edited_at=None
        )
    assert embed.await_count == 1  # the vectors are kept, never embedded again
    assert set(written) == {row.id for row in rows} - {gone}
    assert stored == 4


@pytest.mark.asyncio
async def test_snippets_are_shown_in_the_order_they_were_said():
    """maya#117 (live chat, 2026-12-03): "remind me what the first paragraph was" got the
    draft she had called cheesy, nearest first, above the version that replaced it; the reply
    recalled the rejected one. Oldest first, the replacement comes last."""
    said = datetime(2026, 12, 3, 16, 45, tzinfo=UTC)
    first = MagicMock(
        text="Assistant: When I was 13 ... That night taught me that being calm matters",
        created_at=said,
        message_id="01a23cd0-0000-7000-8000-000000000001",
        chunk_index=0,
    )
    cheesy = MagicMock(
        text="User: its kinda cheesy ngl. i would never say that night taught me",
        created_at=said + timedelta(seconds=9),
        message_id="01a23cd0-0000-7000-8000-000000000002",
        chunk_index=0,
    )
    revised = MagicMock(
        text="Assistant: When I was 13 ... I didn't feel like a hero. I just knew I couldn't freeze",
        created_at=said + timedelta(seconds=9),
        message_id="01a23cd0-0000-7000-8000-000000000003",
        chunk_index=0,
    )
    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session_cm()),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.search_semantic",
            AsyncMock(return_value=[first, revised, cheesy]),
        ),
    ):
        block = await retrieve_for_prompt(
            Settings(chat_history_rag_enabled=True, mock_llm_enabled=True),
            user_id=uuid4(),
            query="the first paragraph of the essay about my brother",
            query_vec=[0.1] * 1536,
            timezone="UTC",
        )
    assert block.index("being calm matters") < block.index("its kinda cheesy")
    assert block.index("its kinda cheesy") < block.index("didn't feel like a hero")


def _v7(at: datetime) -> UUID:
    """A UUIDv7 said at ``at`` (RFC 9562: Unix ms in the first 48 bits, version 7)."""
    ms = int(at.timestamp() * 1000)
    return UUID(int=(ms << 80) | (0x7 << 76) | (0x2 << 62) | 1)


def test_a_snippet_indexed_late_still_comes_in_the_order_it_was_said():
    """A retried index job, or the backfill, stores an earlier message's snippet after a later
    one's (review of #2765): the message's own time orders them, not the store's."""
    said = datetime(2026, 12, 3, 16, 45, tzinfo=UTC)
    draft = MagicMock(message_id=_v7(said), chunk_index=0, created_at=said + timedelta(minutes=5))
    revised = MagicMock(
        message_id=_v7(said + timedelta(seconds=10)), chunk_index=0, created_at=said
    )
    assert in_said_order([revised, draft]) == [draft, revised]


def test_an_older_id_with_no_time_falls_back_to_when_it_was_stored():
    said = datetime(2026, 12, 3, 16, 45, tzinfo=UTC)
    older = MagicMock(message_id=uuid4(), chunk_index=1, created_at=said)
    newer = MagicMock(message_id=uuid4(), chunk_index=0, created_at=said + timedelta(hours=1))
    assert in_said_order([newer, older]) == [older, newer]


def test_a_late_indexed_snippet_is_dated_when_it_was_said():
    said = datetime(2026, 12, 3, 16, 45, tzinfo=UTC)
    row = MagicMock(message_id=_v7(said), created_at=said + timedelta(hours=2))
    assert snippet_date(row, ZoneInfo("UTC"), date(2026, 12, 3)) == " (today 16:45)"


@pytest.mark.asyncio
@pytest.mark.parametrize(("minutes", "stored"), [(5, 0), (-5, 1)])
async def test_a_turn_said_before_a_forget_is_not_indexed_after_it(minutes, stored) -> None:
    """A forget drops the snippets of what it removed; an earlier turn's index job retried
    after it must not put one back. Keyed on the forget's own time (review of #2777)."""
    settings = Settings(chat_history_rag_enabled=True, mock_llm_enabled=True)
    said = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    account = SimpleNamespace(memory_enabled=True, memory_edited_at=None, memory_on_since=None)
    chat_id = uuid4()
    line = SimpleNamespace(
        id=uuid4(),
        chat_id=chat_id,
        role="user",
        created_at=said,
        content="ok. random q, my wifi keeps dropping on my laptop but my phone is fine",
    )

    @asynccontextmanager
    async def _session(*_args: Any, **_kwargs: Any) -> Any:
        yield AsyncMock()

    with (
        patch("app.modules.conversation.history_rag.SessionLocal", _session),
        patch(
            "app.modules.conversation.history_rag.last_forget",
            AsyncMock(return_value=said + timedelta(minutes=minutes)),
        ),
        patch(
            "app.modules.conversation.history_rag.embedding_gateway.embed_many",
            AsyncMock(side_effect=lambda _s, texts, **_kw: [[0.5] * 1536 for _ in texts]),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.replace_chunks_of_messages",
            AsyncMock(),
        ),
        patch("app.modules.conversation.history_rag.chunks_repo.prune_beyond_window", AsyncMock()),
        patch("app.modules.conversation.history_rag.presence_cache.mark_present", AsyncMock()),
        patch(
            "app.modules.conversation.history_rag.users_repo.get_by_id",
            AsyncMock(return_value=account),
        ),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.has_chunks_for_user",
            AsyncMock(return_value=True),
        ),
        patch(
            "app.modules.conversation.history_rag.messages_repo.get_by_id",
            AsyncMock(
                side_effect=lambda _s, message_id, _c: line if message_id == line.id else None
            ),
        ),
    ):
        got = await index_turn_messages(
            settings,
            user_id=uuid4(),
            chat_id=chat_id,
            assistant_message_id=uuid4(),
            memory_on=memory_switch_on,
            user_message_id=line.id,
        )
    assert got == stored


@pytest.mark.asyncio
async def test_a_forget_time_round_trips_and_a_missing_one_is_none(fake_redis) -> None:
    from app.modules.conversation.history_rag import last_forget, note_forget

    user_id = uuid4()
    assert await last_forget(user_id) is None
    at = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    await note_forget(user_id, at)
    assert await last_forget(user_id) == at
    # A chat forget timed by its line, recorded after a later delete, moves it back nowhere.
    await note_forget(user_id, at - timedelta(minutes=5))
    assert await last_forget(user_id) == at


@pytest.mark.asyncio
async def test_a_line_deleted_from_memory_while_it_is_embedded_is_not_stored(fake_redis) -> None:
    """The delete dropped its snippets; the index job under way must not put them back."""
    from app.modules.conversation.history_rag import _embed_and_store, note_forget

    user_id = uuid4()
    message = MagicMock(role="user", content="I have asthma, can I still run a marathon?")
    message.created_at = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)

    async def embed(_settings: Any, texts: list[str], **_kwargs: Any) -> Any:
        await note_forget(user_id, datetime(2026, 12, 3, 9, 1, tzinfo=UTC))
        return [[0.5] * 1536 for _ in texts]

    with (
        patch("app.modules.conversation.history_rag.embedding_gateway.embed_many", embed),
        patch(
            "app.modules.conversation.history_rag.chunks_repo.replace_chunks_of_messages",
            AsyncMock(),
        ) as stored,
    ):
        said_at = {message.id: message.created_at}
        assert await _embed_and_store(Settings(), user_id, [message], said_at) == 0
    stored.assert_not_awaited()
