"""/chats over HTTP: list, rename, archive, delete, messages."""

# ── chats ──────────────────────────────────────────────────────────────────────
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core import jobs as core_jobs
from app.core.config import Settings
from app.modules.chat import service as chat_service
from app.modules.conversation import chats_repository as chats_repo
from app.modules.conversation import messages_repository as messages_repo
from app.tests.api_support import api_user, app_with_user


def test_create_chat():
    from app.models.orm import Chat

    user = api_user()
    chat = MagicMock(spec=Chat)
    chat.id = uuid4()
    chat.title = None
    chat.model = "free-chat"
    chat.pinned = False
    chat.archived = False
    chat.created_at = datetime(2024, 1, 1)
    chat.updated_at = datetime(2024, 1, 1)

    app = app_with_user(user)
    with patch("app.modules.conversation.chats_repository.create", AsyncMock(return_value=chat)):
        client = TestClient(app)
        r = client.post(
            "/chats", headers={"Authorization": "Bearer tok"}, json={"model": "free-chat"}
        )
    assert r.status_code == 201
    assert r.json()["model"] == "free-chat"
    assert "project_id" not in r.json()
    assert "quiz_mode" not in r.json()


def test_create_chat_ignores_retired_project_id():
    from app.models.orm import Chat

    user = api_user()
    app = app_with_user(user)
    chat = MagicMock(spec=Chat)
    chat.id = uuid4()
    chat.title = None
    chat.model = "free-chat"
    chat.pinned = False
    chat.archived = False
    chat.created_at = datetime(2024, 1, 1)
    chat.updated_at = datetime(2024, 1, 1)

    with patch(
        "app.modules.conversation.chats_repository.create", AsyncMock(return_value=chat)
    ) as create:
        client = TestClient(app)
        response = client.post(
            "/chats",
            headers={"Authorization": "Bearer tok"},
            json={"model": "free-chat", "project_id": str(uuid4())},
        )
    assert response.status_code == 201
    assert "project_id" not in response.json()
    assert "project_id" not in create.await_args.kwargs


def test_list_chats():
    user = api_user()
    app = app_with_user(user)
    empty_list: list = []

    with (
        patch(
            "app.modules.conversation.chats_repository.list_recent_page",
            AsyncMock(return_value=(empty_list, None)),
        ),
        patch("app.modules.conversation.chats_repository.list_pinned", AsyncMock(return_value=[])),
        patch(
            "app.modules.conversation.chats_repository.list_archived_page",
            AsyncMock(return_value=(empty_list, None)),
        ),
    ):
        client = TestClient(app)
        r = client.get("/chats", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    assert r.json() == {
        "pinned": [],
        "today": [],
        "yesterday": [],
        "last_7_days": [],
        "this_month": [],
        "older": [],
        "archived": [],
        "next_cursor": None,
        "archived_next_cursor": None,
    }


def test_list_chats_answers_an_unchanged_list_with_304():
    """NET-16: the phone sends back the list's ETag and gets no body when nothing changed."""
    user = api_user()
    app = app_with_user(user)
    with (
        patch(
            "app.modules.conversation.chats_repository.list_recent_page",
            AsyncMock(return_value=([], None)),
        ),
        patch("app.modules.conversation.chats_repository.list_pinned", AsyncMock(return_value=[])),
        patch(
            "app.modules.conversation.chats_repository.list_archived_page",
            AsyncMock(return_value=([], None)),
        ),
    ):
        client = TestClient(app)
        first = client.get("/chats", headers={"Authorization": "Bearer tok"})
        again = client.get(
            "/chats",
            headers={"Authorization": "Bearer tok", "If-None-Match": first.headers["etag"]},
        )
    assert first.status_code == 200
    assert again.status_code == 304
    assert again.content == b""


def test_list_chats_never_overlaps_ops_on_one_session():
    """The dated page and the pinned + archived queries run concurrently, and an AsyncSession can
    only run one operation at a time (asyncpg raises InterfaceError on
    overlap) — so each concurrent query must get its own session. Simulate
    asyncpg's guard: mark a session busy across a yield point and record a
    violation if a second operation lands on it while busy."""
    import asyncio

    user = api_user()
    app = app_with_user(user)
    busy: set[int] = set()
    violations: list[str] = []

    def tracked(name: str, result: object):
        async def impl(s, *args, **kwargs):
            sid = id(s)
            if sid in busy:
                violations.append(name)
            busy.add(sid)
            await asyncio.sleep(0)  # yield so gathered queries interleave
            busy.discard(sid)
            return result

        return impl

    with (
        patch(
            "app.modules.conversation.chats_repository.list_recent_page",
            AsyncMock(side_effect=tracked("dated", ([], None))),
        ),
        patch(
            "app.modules.conversation.chats_repository.list_pinned",
            AsyncMock(side_effect=tracked("pinned", [])),
        ),
        patch(
            "app.modules.conversation.chats_repository.list_archived_page",
            AsyncMock(side_effect=tracked("archived", ([], None))),
        ),
    ):
        client = TestClient(app)
        r = client.get("/chats", headers={"Authorization": "Bearer tok"})

    assert r.status_code == 200
    assert violations == []


def test_get_chat_not_found():
    user = api_user()
    app = app_with_user(user)
    with patch("app.modules.conversation.chats_repository.get_by_id", AsyncMock(return_value=None)):
        client = TestClient(app)
        r = client.get(f"/chats/{uuid4()}", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 404


def _row(role: str, content: str) -> Any:
    from app.models.orm import Message

    row = MagicMock(spec=Message, client_message_id=None)
    row.role = role
    row.content = content
    row.id = uuid4()
    row.model = "free-chat"
    row.feedback = None
    row.completion = None
    row.recalled = False
    row.memory_hints = None
    row.context_summarized = None
    row.search_sources = None
    row.created_at = datetime(2024, 1, 1)
    return row


@pytest.mark.parametrize(
    "before",
    [
        # Greetings first: the page named the chat from "Hi!" and its reply.
        [("user", "Hi!"), ("assistant", "Hello! How can I help?")],
        # A question stopped before its reply: never coupled to the next one's answer.
        [("user", "Explain photosynthesis")],
    ],
)
def test_the_history_page_names_the_chat_from_its_first_exchange_with_a_subject(
    before: list[tuple[str, str]],
) -> None:
    import fakeredis.aioredis

    from app.core.deps import get_redis
    from app.models.orm import Chat

    user = api_user()
    app = app_with_user(user)
    app.dependency_overrides[get_redis] = lambda: fakeredis.aioredis.FakeRedis(
        decode_responses=True
    )
    chat_id = uuid4()
    chat = MagicMock(spec=Chat)
    chat.id = chat_id
    chat.title = None
    question = _row("user", "Explain Rust ownership")
    answer = _row("assistant", "Rust ownership prevents data races.")
    rows = [_row(role, text) for role, text in before] + [question, answer]
    with (
        patch("app.modules.conversation.chats_repository.get_by_id", AsyncMock(return_value=chat)),
        patch(
            "app.modules.conversation.messages_repository.list_page",
            AsyncMock(return_value=(rows, False)),
        ),
        patch.object(core_jobs, "enqueue", AsyncMock()) as enqueue_job,
    ):
        r = TestClient(app).get(
            f"/chats/{chat_id}/messages", headers={"Authorization": "Bearer tok"}
        )

    assert r.status_code == 200
    enqueue_job.assert_awaited_once()
    payload = enqueue_job.call_args.args[2]
    assert payload["user_message"] == question.content
    assert payload["assistant_message"] == answer.content


def test_list_messages_enqueues_topic_backfill():
    import fakeredis.aioredis

    from app.core.deps import get_redis
    from app.models.orm import Chat, Message

    user = api_user()
    app = app_with_user(user)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis

    chat_id = uuid4()
    chat = MagicMock(spec=Chat)
    chat.id = chat_id
    chat.title = None

    user_msg = MagicMock(spec=Message, client_message_id=None)
    user_msg.role = "user"
    user_msg.content = "Explain Rust ownership"
    user_msg.id = uuid4()
    user_msg.model = "free-chat"
    user_msg.feedback = None
    user_msg.completion = None
    user_msg.recalled = False
    user_msg.memory_hints = None
    user_msg.context_summarized = None
    user_msg.search_sources = None
    user_msg.created_at = datetime(2024, 1, 1)

    asst_msg = MagicMock(spec=Message, client_message_id=None)
    asst_msg.role = "assistant"
    asst_msg.content = "Rust ownership prevents data races."
    asst_msg.id = uuid4()
    asst_msg.model = "free-chat"
    asst_msg.feedback = None
    asst_msg.completion = None
    asst_msg.recalled = False
    asst_msg.memory_hints = None
    asst_msg.context_summarized = None
    asst_msg.search_sources = None
    asst_msg.created_at = datetime(2024, 1, 1)

    with (
        patch("app.modules.conversation.chats_repository.get_by_id", AsyncMock(return_value=chat)),
        patch(
            "app.modules.conversation.messages_repository.list_page",
            AsyncMock(return_value=([user_msg, asst_msg], False)),
        ),
        patch("app.modules.chat.service.jobs.enqueue", AsyncMock()) as enqueue_job,
    ):
        client = TestClient(app)
        r = client.get(f"/chats/{chat_id}/messages", headers={"Authorization": "Bearer tok"})
        r2 = client.get(
            f"/chats/{chat_id}/messages",
            headers={"Authorization": "Bearer tok", "If-None-Match": r.headers["etag"]},
        )

    assert r.status_code == 200
    # The same page again: no body (NET-16).
    assert r2.status_code == 304
    enqueue_job.assert_awaited_once()
    assert enqueue_job.call_args.args[1] == "topic"
    # The first reply's title job's key: one title call however many pages are read.
    assert enqueue_job.call_args.kwargs["dedupe_key"] == f"topic:{chat_id}"
    payload = enqueue_job.call_args.args[2]
    assert payload["user_id"] == str(user.id)
    assert payload["user_message"] == user_msg.content
    assert payload["assistant_message"] == asst_msg.content


def test_patch_message_email_rewrites_via_service():
    from app.models.orm import Message

    user = api_user()
    app = app_with_user(user)
    chat_id = uuid4()
    message_id = uuid4()
    asst_msg = MagicMock(spec=Message, client_message_id=None)
    asst_msg.id = message_id
    asst_msg.role = "assistant"
    asst_msg.content = "```email\nTo: a@b.com\nSubject: Hi\n\nShorter\n```"
    asst_msg.model = "free-chat"
    asst_msg.feedback = None
    asst_msg.completion = None
    asst_msg.created_at = datetime(2024, 1, 1)

    with patch(
        "app.modules.chat.service.update_message_email",
        AsyncMock(return_value=asst_msg),
    ) as update:
        client = TestClient(app)
        r = client.patch(
            f"/chats/{chat_id}/messages/{message_id}/email",
            headers={"Authorization": "Bearer tok"},
            json={"to": "a@b.com", "subject": "Hi", "body": "Shorter"},
        )

    assert r.status_code == 200
    assert r.json()["content"].startswith("```email")
    update.assert_awaited_once()


def test_rename_chat_rejects_blank_title():
    user = api_user()
    app = app_with_user(user)
    chat_id = uuid4()
    chat = MagicMock()
    chat.id = chat_id

    with patch("app.modules.conversation.chats_repository.get_by_id", AsyncMock(return_value=chat)):
        client = TestClient(app)
        r = client.patch(
            f"/chats/{chat_id}",
            headers={"Authorization": "Bearer tok"},
            json={"title": '   "'},
        )
    assert r.status_code == 400


def test_today_usage():
    import fakeredis.aioredis

    from app.core.deps import get_redis

    user = api_user()
    app = app_with_user(user)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis

    with patch("app.modules.chat.service.usage_repo.get_for_date", AsyncMock(return_value=None)):
        client = TestClient(app)
        r = client.get("/chats/usage/today", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    data = r.json()
    assert "remaining" in data
    assert "used_tokens" in data
    assert data["remaining"] == data["daily_limit"] - data["used_tokens"]
    assert data["context_token_budget"] == 32_000
    assert data["recent_message_window"] == 20


@pytest.mark.parametrize(
    ("plan", "unlimited", "daily_messages", "left"), [("free", False, 10, 7), ("pro", True, 0, 0)]
)
def test_today_usage_says_whether_messages_are_unlimited(plan, unlimited, daily_messages, left):
    """Pro's chat has no daily cap: no count to show (the phone's "Unlimited messages");
    Free shows what is left of its ten."""
    import asyncio

    import fakeredis.aioredis

    from app.core.deps import get_redis
    from app.services.quota.counters import daily_key, utc_today

    user = api_user(plan=plan)
    app = app_with_user(user)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    asyncio.run(fake_redis.set(daily_key("chatmsg", user.id, utc_today()), 3, ex=600))
    app.dependency_overrides[get_redis] = lambda: fake_redis

    from app.modules.chat import service as chat_service

    with patch.object(chat_service.usage_repo, "get_for_date", AsyncMock(return_value=None)):
        r = TestClient(app).get("/chats/usage/today", headers={"Authorization": "Bearer tok"})
    data = r.json()
    assert data["messages_unlimited"] is unlimited
    assert (data["messages_used"], data["daily_messages"], data["messages_left"]) == (
        3,
        daily_messages,
        left,
    )


def test_today_usage_falls_back_to_db_total_when_redis_flushed():
    """After a Redis flush, the usage display must not reset to zero — it
    reconciles against the DB-recorded total so users see real consumption."""
    import fakeredis.aioredis

    from app.core.deps import get_redis

    user = api_user()
    app = app_with_user(user)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake_redis

    db_usage = MagicMock()
    db_usage.input_tokens = 8_000
    db_usage.output_tokens = 4_000

    with patch(
        "app.modules.chat.service.usage_repo.get_for_date", AsyncMock(return_value=db_usage)
    ):
        client = TestClient(app)
        r = client.get("/chats/usage/today", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    data = r.json()
    # Redis is empty (0); DB total (12_000) wins via the max() reconciliation.
    assert data["used_tokens"] == 12_000
    assert data["input_tokens"] == 8_000
    assert data["output_tokens"] == 4_000
    assert data["remaining"] == data["daily_limit"] - 12_000


# ── delete_chat router ────────────────────────────────────────────────────────


def _app_with_user(user):
    from app.core.deps import get_current_user, get_settings_dep
    from app.main import create_app

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_settings_dep] = lambda: Settings()
    return app


def test_router_delete_chat_204():
    from fastapi.testclient import TestClient

    user = MagicMock()
    user.id = uuid4()
    app = _app_with_user(user)

    with patch("app.modules.chat.service.delete_chat", AsyncMock(return_value=None)):
        client = TestClient(app)
        r = client.delete(f"/chats/{uuid4()}", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 204


def test_router_delete_chat_404():
    from fastapi.testclient import TestClient

    user = MagicMock()
    user.id = uuid4()
    app = _app_with_user(user)

    with patch("app.modules.conversation.chats_repository.get_by_id", AsyncMock(return_value=None)):
        client = TestClient(app)
        r = client.delete(f"/chats/{uuid4()}", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize(("messages", "deleted"), [(False, True), (True, False)])
async def test_delete_if_empty_keeps_a_chat_with_messages(messages: bool, deleted: bool):
    """The phone drops an unused draft in one request (code-health audit NET-13)."""
    from app.modules.chat import service as chats_service

    chat = MagicMock()
    session = AsyncMock()
    user = MagicMock()
    user.id = uuid4()
    with (
        patch.object(chats_repo, "get_by_id", AsyncMock(return_value=chat)),
        patch.object(chats_repo, "forget_chat"),
        patch.object(messages_repo, "chat_has_messages", AsyncMock(return_value=messages)),
    ):
        await chats_service.delete_chat(session, user, uuid4(), settings=Settings(), if_empty=True)
    assert session.delete.await_count == (1 if deleted else 0)


def test_router_passes_if_empty():
    from fastapi.testclient import TestClient

    user = MagicMock()
    user.id = uuid4()
    app = _app_with_user(user)

    with patch("app.modules.chat.service.delete_chat", AsyncMock(return_value=None)) as delete:
        client = TestClient(app)
        r = client.delete(
            f"/chats/{uuid4()}?if_empty=true", headers={"Authorization": "Bearer tok"}
        )
    assert r.status_code == 204
    assert delete.await_args.kwargs["if_empty"] is True


@pytest.mark.asyncio
async def test_delete_chat_keeps_library_attachments():
    """Chat delete must not purge Library files — only the conversation."""
    from app.models.orm import User
    from app.modules.chat import service as chats_service

    user = MagicMock(spec=User)
    user.id = uuid4()
    chat = MagicMock()
    chat.id = uuid4()
    session = AsyncMock()
    settings = Settings()

    with (
        patch.object(chats_repo, "get_by_id", AsyncMock(return_value=chat)),
        patch(
            "app.modules.attachments.lifecycle.detach_attachments_for_messages",
            AsyncMock(return_value=["user/file"]),
        ) as detach_mock,
        patch(
            "app.modules.attachments.lifecycle.delete_storage_keys",
            AsyncMock(return_value=[]),
        ) as delete_keys,
        patch(
            "app.modules.attachments.lifecycle.enqueue_failed_storage_deletes",
            AsyncMock(),
        ) as enqueue,
    ):
        await chats_service.delete_chat(session, user, chat.id, settings=settings)

    detach_mock.assert_not_awaited()
    session.delete.assert_called_once_with(chat)
    session.commit.assert_awaited_once()
    delete_keys.assert_not_awaited()
    enqueue.assert_not_awaited()


def test_archived_chats_page_by_cursor_past_the_drawer():
    """GET /chats/archived reads on from the drawer's ``archived_next_cursor``."""
    user = api_user()
    app = app_with_user(user)
    page = AsyncMock(return_value=([], "next-page"))
    with patch.object(chats_repo, "list_archived_page", page):
        client = TestClient(app)
        r = client.get(
            "/chats/archived?cursor=abc&limit=20", headers={"Authorization": "Bearer tok"}
        )
    assert r.status_code == 200
    assert r.json() == {"items": [], "next_cursor": "next-page"}
    assert page.await_args.kwargs == {"limit": 20, "cursor": "abc"}


def test_bulk_chats_runs_one_request_and_caps_the_selection():
    """One request for the whole selection (it was one per chat, past the rate limit)."""
    from app.modules.chat import service as chats_service

    user = api_user()
    app = app_with_user(user)
    ids = [str(uuid4()) for _ in range(3)]
    bulk = AsyncMock(return_value=[ids[0], ids[1]])
    with patch.object(chats_service, "bulk_chats", bulk):
        client = TestClient(app)
        ok = client.post(
            "/chats/bulk",
            json={"action": "archive", "chat_ids": ids},
            headers={"Authorization": "Bearer tok"},
        )
        too_many = client.post(
            "/chats/bulk",
            json={"action": "delete", "chat_ids": [str(uuid4()) for _ in range(201)]},
            headers={"Authorization": "Bearer tok"},
        )
        wrong = client.post(
            "/chats/bulk",
            json={"action": "pin", "chat_ids": ids},
            headers={"Authorization": "Bearer tok"},
        )
    assert ok.status_code == 200
    assert ok.json() == {"changed": ids[:2]}
    assert bulk.await_args.kwargs["action"] == "archive"
    assert [str(i) for i in bulk.await_args.kwargs["chat_ids"]] == ids
    assert (too_many.status_code, wrong.status_code) == (422, 422)


def _page_message(role: str, content: str):
    from app.models.orm import Message

    message = MagicMock(spec=Message, client_message_id=None)
    message.role, message.content, message.id = role, content, uuid4()
    message.model, message.feedback, message.completion = "free-chat", None, None
    message.recalled, message.memory_hints = False, None
    message.context_summarized, message.search_sources = None, None
    message.created_at = datetime(2024, 1, 1)
    return message


def test_a_rejected_title_is_named_once_and_the_backfill_stops():
    """A model answer the title rejects ("Title") left the chat unnamed, and every page read
    after 5 minutes queued the title job again, a model call each time. It is now named from
    the user's words on that one call, and the next page read queues nothing."""
    import asyncio

    import fakeredis.aioredis

    from app.core import jobs
    from app.core.deps import get_redis
    from app.gateways import litellm_gateway
    from app.models.orm import Chat
    from app.modules.chat import titles
    from app.tests.fakes import FakeSessionCM

    user = api_user()
    app = app_with_user(user)
    app.dependency_overrides[get_redis] = lambda: fakeredis.aioredis.FakeRedis(
        decode_responses=True
    )
    chat_id = uuid4()
    chat = MagicMock(spec=Chat)
    chat.id, chat.title = chat_id, None
    page = [_page_message("user", "Explain Rust ownership"), _page_message("assistant", "Rust...")]
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")

    with (
        patch("app.modules.conversation.chats_repository.get_by_id", AsyncMock(return_value=chat)),
        patch(
            "app.modules.conversation.messages_repository.list_page",
            AsyncMock(return_value=(page, False)),
        ),
        patch.object(jobs, "enqueue", AsyncMock()) as enqueue_job,
        patch.object(
            litellm_gateway, "complete_text", new_callable=AsyncMock, return_value="Title"
        ) as complete,
        patch.object(titles, "SessionLocal", side_effect=[FakeSessionCM(AsyncMock())]),
        patch(
            "app.modules.conversation.chats_repository.set_title_if_empty",
            AsyncMock(return_value=True),
        ) as set_title,
    ):
        client = TestClient(app)
        client.get(f"/chats/{chat_id}/messages", headers={"Authorization": "Bearer tok"})
        payload = enqueue_job.call_args.args[2]
        applied = asyncio.run(
            titles.generate_chat_title(
                settings,
                chat_id,
                payload["user_message"],
                payload["assistant_message"],
                user_id=user.id,
            )
        )
        chat.title = set_title.await_args.args[2]
        # A fresh Redis: the 5-minute backfill lock has run out, and still nothing queues.
        app.dependency_overrides[get_redis] = lambda: fakeredis.aioredis.FakeRedis(
            decode_responses=True
        )
        client.get(f"/chats/{chat_id}/messages", headers={"Authorization": "Bearer tok"})

    assert applied is True
    complete.assert_awaited_once()
    assert chat.title == "Explain Rust ownership"
    enqueue_job.assert_awaited_once()


def test_turn_lookup_uses_the_authenticated_user_and_both_route_ids():
    user = api_user()
    chat_id, client_id = uuid4(), uuid4()
    client = TestClient(app_with_user(user))
    status = AsyncMock(return_value={"state": "unknown", "messages": []})
    with patch.object(chat_service, "turn_status", status):
        response = client.get(
            f"/chats/{chat_id}/turns/{client_id}", headers={"Authorization": "Bearer tok"}
        )
    assert response.status_code == 200
    assert response.json() == {"state": "unknown", "messages": []}
    assert status.await_args.args[2:] == (user, chat_id, client_id)
