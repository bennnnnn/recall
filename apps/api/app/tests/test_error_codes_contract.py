"""The refusals a client switches on, as the API sends them (code-health audit DUP-10).

The phone recovered a refusal's meaning by matching the server's English (``/content
type/``), so a reworded message silently changed what it
did. Each refusal now names a ``code``. ``docs/fixtures/error_codes.json`` is written
here from real requests (``UPDATE_ERROR_CODES=1``) and read by the phone's tests, which
key their words and actions on the codes.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import fakeredis.aioredis
import jwt as pyjwt
import pytest
from fastapi.testclient import TestClient
from google.auth.exceptions import TransportError
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import get_current_user, get_settings_dep
from app.core.spend_counter import MICRO_USD_PER_USD, bind_spender, spend_key, user_spend_key
from app.main import create_app
from app.models.orm import User
from app.modules.account.email_authority import AccountExistsError
from app.modules.attachments.pasted_text import PASTED_TEXT_MAX_BYTES
from app.services.quota import IMAGE_GENERATION_SPEND_CAP_MESSAGE, counters

FIXTURE = Path(__file__).resolve().parents[4] / "docs" / "fixtures" / "error_codes.json"
_AUTH = {"Authorization": "Bearer tok"}


def _client(user: Any, settings: Settings | None = None, *, spender: bool = False) -> TestClient:
    async def db() -> Any:
        yield SimpleNamespace(refresh=AsyncMock(), commit=AsyncMock(), rollback=AsyncMock())

    async def signed_in() -> Any:
        # As ``get_current_user`` does: the request's costs are this user's.
        bind_spender(user.id, user.plan)
        return user

    app = create_app()
    app.dependency_overrides[get_current_user] = signed_in if spender else lambda: user
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_settings_dep] = lambda: settings or Settings()
    return TestClient(app)


def _user(*, consented: bool = True) -> Any:
    user = MagicMock(spec=User)
    user.id = uuid4()
    user.plan = "free"
    user.ai_data_consent_at = object() if consented else None
    return user


def _refusal(response: Any) -> dict[str, Any]:
    return {"status": response.status_code, "detail": response.json()["detail"]}


async def _seed(redis: Any, key: str, value: int) -> None:
    await redis.set(key, value, ex=60)


def _presign(
    content_type: str,
    size_bytes: int,
    *,
    at_daily_cap: bool = False,
    messages_used: bool = False,
    library_full: bool = False,
    busy: bool = False,
    purpose: str = "chat",
) -> Any:
    """POST /attachments/presign: Pro at its day's documents, or Free (whose uploads
    follow its messages) with none of the day's messages left."""
    user = _user()
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    day = counters.utc_today().isoformat()
    if at_daily_cap:
        user.plan = "pro"
        cap = counters.limit("document_upload", user, Settings())
        asyncio.run(_seed(fake_redis, f"docup:{user.id}:{day}", cap))
    if messages_used:
        cap = counters.limit("chat_message", user, Settings())
        asyncio.run(_seed(fake_redis, f"chatmsg:{user.id}:{day}", cap))
    if busy:
        # Another presign of the account's holds the Library's turn the whole wait.
        asyncio.run(_seed(fake_redis, f"recall:library_presign:{user.id}", 1))
    stored = Settings().library_storage_bytes if library_full else 0
    with (
        patch("app.modules.attachments.storage_quota.PRESIGN_WAIT_SECONDS", 0.1),
        patch("app.modules.attachments.upload.get_redis_client", return_value=fake_redis),
        patch(
            "app.modules.attachments.storage_quota.stored_bytes",
            AsyncMock(return_value=stored),
        ),
    ):
        return _client(user).post(
            "/attachments/presign",
            headers=_AUTH,
            json={"content_type": content_type, "size_bytes": size_bytes, "purpose": purpose},
        )


def _transcribe(
    *,
    at_daily_cap: bool = False,
    allowed: bool = True,
    spend_capped: bool = False,
    user_capped: bool = False,
    settings: Settings | None = None,
    transcript: str | None = "words",
) -> Any:
    """POST /speech/transcribe for a Pro user, at the day's cap or past the minute's rate,
    with the day's global spend cap reached, at the user's own daily ceiling, on a server
    with voice input off (``settings``), or with no transcript from the provider."""
    user = _user()
    user.plan = "pro"
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    if at_daily_cap:
        cap = counters.limit("speech_transcription", user, Settings())
        key = counters.daily_key("speech", user.id, counters.utc_today())
        asyncio.run(_seed(fake_redis, key, cap))
    if spend_capped:
        asyncio.run(_seed(fake_redis, spend_key(), 2 * MICRO_USD_PER_USD))
    if user_capped:
        asyncio.run(_seed(fake_redis, user_spend_key(user.id), 6 * MICRO_USD_PER_USD))
    with (
        patch("app.modules.speech.api.get_redis_client", return_value=fake_redis),
        patch(
            "app.modules.speech.gates.allow_request_unless_down",
            AsyncMock(return_value=allowed),
        ),
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
        patch(
            "app.modules.speech.api.speech_service.transcribe_audio",
            AsyncMock(return_value=transcript),
        ),
    ):
        configured = settings or Settings(daily_global_spend_usd=1.0)
        return _client(user, configured, spender=user_capped).post(
            "/speech/transcribe",
            headers=_AUTH,
            json={"audio_base64": base64.b64encode(b"audio").decode(), "filename": "a.m4a"},
        )


def _memory_edited_to_nothing() -> Any:
    """PATCH /memories/{id} with text that normalizes to no words (only dots)."""
    return _client(_user()).patch(f"/memories/{uuid4()}", headers=_AUTH, json={"text": "..."})


def _memory_instruct(*, spend_capped: bool = False, allowed: bool = True) -> Any:
    """POST /memories/instruct while the day's spend cap is reached, past the hour's
    edits (``allowed``), or (below both) while another write holds the user's memory."""
    with (
        patch(
            "app.modules.memory.api.allow_request_unless_down",
            AsyncMock(return_value=allowed),
        ),
        patch("app.modules.memory.api.get_redis_client", return_value=MagicMock()),
        patch(
            "app.modules.memory.api.quota_service.global_spend_exceeded",
            AsyncMock(return_value=spend_capped),
        ),
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
        patch("app.core.rate_limit.allow_request", AsyncMock(return_value=True)),
        patch("app.modules.memory.locks.take_memory_write_lock", AsyncMock(return_value=None)),
    ):
        return _client(_user()).post(
            "/memories/instruct", headers=_AUTH, json={"instruction": "Remember I like tea"}
        )


def _live_talk(
    *,
    settings: Settings | None = None,
    plan: str = "pro",
    consented: bool = True,
    **refused: bool,
) -> dict[str, Any]:
    """A live talk turn's gates (``speech.live_socket``), refused where ``refused`` says.

    Live talk answers on its socket, where each refusal is an ``error`` frame with this code
    and message; the fixture keeps them in the HTTP shape the phone's tests read.
    ``rate_limited``: the turn's per-minute limit is used up; ``spend_capped``: the voice
    spend breaker is open; ``minutes_used``: the month has no seconds left.
    """
    from app.modules.speech import live_socket
    from app.modules.speech.gates import SpeechRefusedError, require_speech_rate
    from app.services import quota as quota_service

    user = _user(consented=consented)
    user.plan = plan
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    on = settings or Settings(speech_live_talk_enabled=True, monthly_live_talk_minutes_pro=60)

    async def turn() -> None:
        if refused.get("minutes_used"):
            cycle = quota_service.live_talk_cycle(user, on)
            await quota_service.charge_live_talk_seconds(redis, user.id, cycle, 3600)
        await live_socket._gate(redis, on, user)
        await require_speech_rate(
            redis, on, f"speech_live_rl:{user.id}", quota_service.LIVE_TALK_RATE_LIMIT_MESSAGE
        )

    with (
        patch(
            "app.modules.speech.gates.allow_request_unless_down",
            AsyncMock(return_value=not refused.get("rate_limited")),
        ),
        patch(
            "app.services.quota.global_spend_exceeded",
            AsyncMock(return_value=refused.get("spend_capped", False)),
        ),
    ):
        try:
            asyncio.run(turn())
        except SpeechRefusedError as exc:
            return {"status": exc.status_code, "detail": exc.body()}
    raise AssertionError("the live talk turn was not refused")


def _generate(code: str) -> Any:
    """POST /images/generate refused the way the picture service refuses."""
    from app.modules.images.generation import ImageGenerationError

    refusals = {
        "daily_limit": ImageGenerationError(
            "No more pictures today.",
            status_code=429,
            code="daily_limit",
            feature="image_generation",
        ),
        "content_blocked": ImageGenerationError(
            "That picture can't be made.",
            status_code=422,
            code="content_blocked",
            feature="image_generation",
        ),
        "spend_cap": ImageGenerationError(
            IMAGE_GENERATION_SPEND_CAP_MESSAGE, status_code=429, code="spend_cap"
        ),
        # The image service failed (generation.py's 502s): the code is the status's.
        "upstream_failed": ImageGenerationError("Could not generate image", status_code=502),
        # Pictures switched off on this server, and a request it cannot use (its reference
        # photos): asking again fails the same way.
        "not_available": ImageGenerationError(
            "Not available", status_code=404, code="not_available"
        ),
        "invalid": ImageGenerationError("Reference must be an image", status_code=400),
    }
    with (
        patch(
            "app.modules.images.api.image_generation_service.generate_for_chat",
            AsyncMock(side_effect=refusals[code]),
        ),
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
    ):
        return _client(_user()).post(
            "/images/generate", headers=_AUTH, json={"chat_id": str(uuid4()), "prompt": "a cat"}
        )


_APPLE_PAYLOAD = {"sub": "apple-1", "email": "person@icloud.com", "email_verified": "true"}
_GOOGLE_PAYLOAD = {"sub": "google-1", "email": "person@gmail.com", "email_verified": True}


def _sign_in(
    provider: str,
    *,
    settings: Settings | None = None,
    google: Any = None,
    apple: Any = None,
    address_allowed: bool = True,
    redis_down: bool = False,
) -> Any:
    """POST /auth/<provider> as the phone sends it, refused where the refusal starts.

    ``google`` stands in for Google's verify (its return value, or the error it raises);
    ``apple`` for the Apple payload the gateway accepted. No account holds the identity.
    ``redis_down``: the limits' counter cannot be read.
    """
    verify = (
        MagicMock(side_effect=google)
        if isinstance(google, Exception)
        else MagicMock(return_value=google)
    )
    bodies = {
        "google": {"id_token": "token"},
        "apple": {"id_token": "token", "nonce": "nonce"},
        "dev": {"email": "dev@recall.local"},
    }
    with (
        patch("app.gateways.google_auth.id_token.verify_oauth2_token", verify),
        patch(
            "app.modules.account.service.verify_apple_id_token",
            AsyncMock(return_value=apple),
        )
        if apple is not None
        else nullcontext(),
        patch(
            "app.core.rate_limit.allow_request",
            AsyncMock(side_effect=RedisConnectionError("down")),
        )
        if redis_down
        else patch(
            "app.modules.account.signin_limit.address_allowed",
            AsyncMock(return_value=address_allowed),
        ),
        patch(
            "app.modules.account.service.users_repo.get_by_google_sub", AsyncMock(return_value=None)
        ),
        patch(
            "app.modules.account.service.users_repo.get_by_apple_sub", AsyncMock(return_value=None)
        ),
    ):
        return _client(_user(), settings).post(f"/auth/{provider}", json=bodies[provider])


def _apple_token(kid: str) -> str:
    """A token whose header names ``kid``: Apple's keys are looked up before its signature."""
    return pyjwt.encode(
        {"sub": "apple-1"}, "secret-32-bytes-long-enough-for-hs256", headers={"kid": kid}
    )


def _apple(token: str, *, keys: list[dict[str, Any]] | None = None) -> Any:
    """POST /auth/apple through the real gateway; Apple's keys are ``keys``, or unreachable."""
    response = MagicMock(raise_for_status=lambda: None, json=lambda: {"keys": keys or []})
    client = MagicMock(get=AsyncMock(return_value=response))
    with (
        patch("app.gateways.apple_auth.get_pooled_client", return_value=client)
        if keys is not None
        else nullcontext(),
        patch("app.modules.account.signin_limit.address_allowed", AsyncMock(return_value=True)),
    ):
        return _client(_user()).post("/auth/apple", json={"id_token": token, "nonce": "nonce"})


def _email_sign_in() -> Any:
    """POST /auth/email, the store-review login, with a password that is not the account's."""
    from app.core.password_hash import hash_password

    settings = Settings(
        review_login_email="reviewer@raylem.app",
        review_login_password_hash=hash_password("the review password"),
    )
    with (
        patch(
            "app.modules.account.signin_limit.review_address_allowed",
            AsyncMock(return_value=True),
        ),
        patch("app.modules.account.signin_limit.require_identity", AsyncMock()),
    ):
        return _client(_user(), settings).post(
            "/auth/email", json={"email": "reviewer@raylem.app", "password": "a guess"}
        )


def _email_code(
    path: str, body: dict[str, Any], deliver: Any = None, *, account: bool = False
) -> Any:
    """An email-code sign-in step over a fresh fake Redis and an email provider answering
    ``deliver``; with ``account``, a code is first sent to the account at the address."""
    from app.gateways.email_gateway import EmailOutcome, EmailResult

    outcome = deliver or EmailOutcome.SENT
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    holder = _user() if account else None
    if holder is not None:
        holder.email = body["email"]
        holder.locale = "en"
    with (
        patch("app.core.deps.get_redis_client", return_value=redis),
        patch("app.core.rest_rate_limit.get_redis_client", return_value=redis),
        patch("app.repositories.users.get_by_address", AsyncMock(return_value=holder)),
        patch(
            "app.gateways.email_gateway.deliver_email",
            AsyncMock(return_value=EmailResult(outcome)),
        ),
    ):
        client = _client(_user())
        if holder is not None:
            client.post("/auth/email/start", json={"email": body["email"]})
        return client.post(path, json=body)


def _email_code_refusals() -> dict[str, dict[str, Any]]:
    from app.gateways.email_gateway import EmailOutcome

    start = {"email": "nobody@example.com"}
    new = {**start, "password": "a new password"}
    return {
        "email_code_wrong": _refusal(
            _email_code("/auth/email/code", {**new, "code": "not it"}, account=True)
        ),
        "email_code_expired": _refusal(_email_code("/auth/email/code", {**new, "code": "123456"})),
        "email_code_unsent": _refusal(_email_code("/auth/email/start", start, EmailOutcome.RETRY)),
        "email_code_undeliverable": _refusal(
            _email_code("/auth/email/start", start, EmailOutcome.REJECTED)
        ),
        "email_code_limited": _refusal(_email_code_past_the_hour(start)),
        "sign_in_try_later": _refusal(_sign_up_past_the_hour(new)),
    }


def _email_code_past_the_hour(start: dict[str, Any]) -> Any:
    """A start from an IP past its starts for the hour."""
    with patch("app.modules.account.signin_limit.CODE_SENDS_PER_IP_PER_HOUR", 0):
        return _email_code("/auth/email/start", start)


def _sign_up_past_the_hour(body: dict[str, Any]) -> Any:
    """A sign-up from an IP past its sign-ups for the hour."""
    with patch("app.modules.account.signin_limit.SIGN_UPS_PER_IP_PER_HOUR", 0):
        return _email_code("/auth/email/signup", body)


def _sign_in_bodies() -> dict[str, dict[str, Any]]:
    """Every refusal of /auth/google, /auth/apple, /auth/dev and /auth/email the login
    screen words."""
    no_apple = Settings(apple_client_id="")
    # Before any case keeps Apple's keys: a kid they lack refetches once per interval only.
    apple_unavailable = _refusal(_apple(_apple_token("any-kid")))
    return {
        "sign_in_rate_limited": _refusal(_sign_in("google", address_allowed=False)),
        "sign_in_unavailable": _refusal(_sign_in("google", redis_down=True)),
        "google_token_invalid": _refusal(_sign_in("google", google=ValueError("bad token"))),
        "google_unavailable": _refusal(_sign_in("google", google=TransportError("down"))),
        "google_email_unverified": _refusal(
            _sign_in("google", google={**_GOOGLE_PAYLOAD, "email_verified": False})
        ),
        "google_email_missing": _refusal(
            _sign_in("google", google={**_GOOGLE_PAYLOAD, "email": ""})
        ),
        "apple_not_configured": _refusal(_sign_in("apple", settings=no_apple)),
        "apple_token_invalid": _refusal(_apple("not-a-token", keys=[])),
        "apple_key_unknown": _refusal(_apple(_apple_token("unknown-kid"), keys=[])),
        "apple_unavailable": apple_unavailable,
        "apple_email_unverified": _refusal(
            _sign_in("apple", apple={**_APPLE_PAYLOAD, "email_verified": "false"})
        ),
        "apple_email_missing": _refusal(_sign_in("apple", apple={**_APPLE_PAYLOAD, "email": None})),
        "dev_auth_disabled": _refusal(_sign_in("dev", settings=Settings(dev_auth_enabled=False))),
        "email_sign_in_failed": _refusal(_email_sign_in()),
        **_email_code_refusals(),
    }


def _outage() -> Any:
    """A read while Redis is down: the request limiter cannot count, so it answers what any
    route's database or Redis outage answers (``core/unavailable.py``)."""
    with patch(
        "app.core.rest_rate_limit.allow_request",
        AsyncMock(side_effect=RedisConnectionError("down")),
    ):
        return _client(_user()).get("/todos/page", headers=_AUTH)


def _over_the_limit() -> Any:
    """A read past the request limiter's minute (``core/rest_rate_limit.py``)."""
    with patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=False)):
        return _client(_user()).get("/todos/page", headers=_AUTH)


def _chat_over_its_limit() -> Any:
    """A Regenerate past the chat stream's own per-user limit (``require_chat_rate_limit``)."""
    # The limit's own counter says no (core.rate_limit), so the route's real check runs.
    with (
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
        patch("app.core.rate_limit.allow_request", AsyncMock(return_value=False)),
    ):
        return _client(_user()).post(f"/chats/{uuid4()}/regenerate/stream", headers=_AUTH, json={})


def _refresh_over_its_limit() -> Any:
    """A refresh past its per-address limit (``modules/account/refresh_limit.py``)."""
    with patch("app.modules.account.refresh_limit.address_allowed", AsyncMock(return_value=False)):
        return _client(_user()).post("/auth/refresh", json={"refresh_token": "token"})


def _link_preview(*, allowed: bool = True, busy: bool = False) -> Any:
    """GET /link-preview past the user's minute, or with their most previews loading."""
    from app.modules.link_preview.service import LinkPreviewBusyError

    with (
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
        patch("app.modules.link_preview.api.get_redis_client", return_value=MagicMock()),
        patch(
            "app.modules.link_preview.api.allow_request_unless_down",
            AsyncMock(return_value=allowed),
        ),
        patch(
            "app.modules.link_preview.api.fetch_link_preview_cached",
            AsyncMock(side_effect=LinkPreviewBusyError() if busy else None),
        ),
    ):
        return _client(_user()).get(
            "/link-preview", headers=_AUTH, params={"url": "https://example.com/a"}
        )


def _export_busy() -> Any:
    """GET /auth/me/export past the hour's exports (one runs at a time, a few an hour)."""
    with (
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
        patch("app.modules.account.api.allow_request_unless_down", AsyncMock(return_value=False)),
    ):
        return _client(_user()).get("/auth/me/export", headers=_AUTH)


def _todo_at_cap() -> Any:
    """POST /todos with the account's open to-dos at the cap (``todos/limits.py``)."""
    from app.modules.todos.limits import OPEN_TODOS_MAX
    from app.tests.fakes import fake_session

    session = fake_session(scalar=AsyncMock(return_value=OPEN_TODOS_MAX))
    client = _client(_user())
    client.app.dependency_overrides[get_db] = lambda: session  # type: ignore[attr-defined]
    with patch("app.modules.todos.repository.next_sort_order", AsyncMock(return_value=0)):
        return client.post("/todos", headers=_AUTH, json={"content": "One more"})


def _todo_duplicate() -> Any:
    """PATCH /todos/{id} that would give an open to-do the title and time of another
    (``uq_todo_open_content_due``): the refusal ``todos.crud`` raises for it."""
    from app.modules.todos import crud as todos_crud

    duplicate = todos_crud._duplicate(has_time=True)
    with patch("app.modules.todos.api.todos_crud.update_todo", AsyncMock(side_effect=duplicate)):
        return _client(_user()).patch(f"/todos/{uuid4()}", headers=_AUTH, json={"content": "Gym"})


def _account_delete_unconfirmed() -> Any:
    """DELETE /auth/me with a bearer token and no confirmation."""
    return _client(_user()).delete("/auth/me", headers=_AUTH)


def _deleted_account_retry() -> Any:
    """DELETE /auth/me sent again after the delete committed: the delete ended every session,
    and the account's row is gone (``core/deps.py``), so the phone knows it is done."""
    import time

    from app.core.access_tokens import create_access_token, revoked_since_key
    from app.core.deps import get_redis
    from app.tests.fakes import fake_session

    settings = Settings(jwt_secret="x" * 32)
    user_id = uuid4()
    token = create_access_token(user_id, settings)
    fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    asyncio.run(_seed(fake_redis, revoked_since_key(user_id), int(time.time()) + 5))
    app = create_app()
    app.dependency_overrides[get_db] = lambda: fake_session()
    app.dependency_overrides[get_settings_dep] = lambda: settings
    app.dependency_overrides[get_redis] = lambda: fake_redis
    with (
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
        patch("app.core.deps.users_repo.get_by_id", AsyncMock(return_value=None)),
    ):
        return TestClient(app).request(
            "DELETE", "/auth/me", headers={"Authorization": f"Bearer {token}"}, json={}
        )


def _share(*, allowed: bool = True) -> Any:
    """POST /chats/{id}/share past the hour's links, or with the account's links at the cap."""
    from app.core.deps import get_redis
    from app.modules.sharing.service import SHARE_MAX_PER_USER

    client = _client(_user())
    client.app.dependency_overrides[get_redis] = lambda: MagicMock()  # type: ignore[attr-defined]
    chat = SimpleNamespace(id=uuid4(), title="Quadratics")
    with (
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
        patch("app.modules.sharing.api.allow_request_unless_down", AsyncMock(return_value=allowed)),
        patch("app.modules.sharing.service.chat_history.get_chat", AsyncMock(return_value=chat)),
        patch(
            "app.modules.sharing.service.shares_repo.count_for_user",
            AsyncMock(return_value=SHARE_MAX_PER_USER),
        ),
    ):
        return client.post(f"/chats/{chat.id}/share", headers=_AUTH)


def _confirm_still_verifying() -> Any:
    """POST /attachments/{id}/confirm while another request is still checking the upload."""
    workflow = "app.modules.attachments.workflow"
    with (
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
        patch(
            f"{workflow}.attachments_repo.get_by_id",
            AsyncMock(return_value=SimpleNamespace(verified_at=None)),
        ),
        patch(f"{workflow}.get_storage_gateway", return_value=MagicMock()),
        patch(
            f"{workflow}.verify_upload_once",
            AsyncMock(return_value=SimpleNamespace(busy=True, error=None, removed=False)),
        ),
    ):
        return _client(_user()).post(f"/attachments/{uuid4()}/confirm", headers=_AUTH)


def _presign_attachments_off() -> Any:
    """POST /attachments/presign with uploads switched off (``attachments_enabled``)."""
    with patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)):
        return _client(_user(), Settings(attachments_enabled=False)).post(
            "/attachments/presign",
            headers=_AUTH,
            json={"content_type": "image/png", "size_bytes": 128},
        )


def _delete_everything_unconfirmed(path: str) -> Any:
    """DELETE /chats or /memories with a bearer token and no confirmation."""
    return _client(_user()).delete(path, headers=_AUTH)


def _too_old_build() -> Any:
    """A build below ``MIN_APP_VERSION``: refused before any route (core/app_version_gate.py)."""
    settings = Settings(
        min_app_version="1.4.0",
        cors_origins="https://example.com",
        share_app_store_url="https://apps.apple.com/app/raylem/id0000000000",
        share_play_store_url="https://play.google.com/store/apps/details?id=com.raylem.app",
    )
    with patch("app.main.get_settings", return_value=settings):
        client = _client(_user(), settings)
    with patch("app.core.rest_rate_limit.allow_request", AsyncMock()) as limit:
        response = client.get(
            "/chats",
            headers={**_AUTH, "X-App-Version": "1.3.0+40", "Origin": "https://example.com"},
        )
    assert response.headers["access-control-allow-origin"] == "https://example.com"
    assert response.headers["x-request-id"]
    limit.assert_not_awaited()
    return response


def _bodies() -> dict[str, dict[str, Any]]:
    with (
        patch("app.core.rest_rate_limit.allow_request", AsyncMock(return_value=True)),
    ):
        consent = _client(_user(consented=False)).post(
            "/memories/instruct", headers=_AUTH, json={"instruction": "Be brief"}
        )
    with (
        patch(
            "app.modules.account.api.auth_service.login_with_google",
            AsyncMock(side_effect=AccountExistsError("apple")),
        ),
        patch("app.modules.account.signin_limit.address_allowed", AsyncMock(return_value=True)),
    ):
        exists = _client(_user()).post("/auth/google", json={"id_token": "token"})
    return {
        "service_unavailable": _refusal(_outage()),
        "rate_limited": _refusal(_over_the_limit()),
        # Each route's own limit over its minute answers the same code.
        "chat_rate_limited": _refusal(_chat_over_its_limit()),
        "refresh_rate_limited": _refusal(_refresh_over_its_limit()),
        "link_preview_rate_limited": _refusal(_link_preview(allowed=False)),
        "link_preview_busy": _refusal(_link_preview(busy=True)),
        "consent_required": _refusal(consent),
        "account_exists": _refusal(exists),
        "account_delete_unconfirmed": _refusal(_account_delete_unconfirmed()),
        "account_deleted": _refusal(_deleted_account_retry()),
        "chats_delete_all_unconfirmed": _refusal(_delete_everything_unconfirmed("/chats")),
        "memories_delete_all_unconfirmed": _refusal(_delete_everything_unconfirmed("/memories")),
        "todo_limit": _refusal(_todo_at_cap()),
        "todo_duplicate": _refusal(_todo_duplicate()),
        "presign_unsupported_type": _refusal(_presign("application/x-msdownload", 100)),
        # The schema caps the size: FastAPI's own 422, which the phone reads as too large.
        "presign_too_large": {
            "status": (too_large := _presign("image/png", 10_485_761)).status_code,
            "detail": too_large.json()["detail"],
        },
        "presign_daily_limit": _refusal(_presign("application/pdf", 128, at_daily_cap=True)),
        "presign_messages_used": _refusal(_presign("image/png", 128, messages_used=True)),
        "presign_busy": _refusal(_presign("image/png", 128, busy=True)),
        "presign_storage_full": _refusal(_presign("image/png", 128, library_full=True)),
        # Switched off, or no storage behind it: no outage, so not ``unavailable``.
        "presign_attachments_off": _refusal(_presign_attachments_off()),
        # Another request still checking the file: the phone asks again after Retry-After.
        "upload_verifying": {
            **_refusal(verifying := _confirm_still_verifying()),
            "retry_after": verifying.headers.get("retry-after"),
        },
        # The account's links at the cap (Settings lists them), and the hour's links made.
        "share_limit": _refusal(_share()),
        "share_rate_limited": _refusal(_share(allowed=False)),
        "presign_paste_too_long": _refusal(
            _presign("text/plain", PASTED_TEXT_MAX_BYTES + 1, purpose="paste")
        ),
        "dictation_daily_limit": _refusal(_transcribe(at_daily_cap=True)),
        "dictation_rate_limited": _refusal(_transcribe(allowed=False)),
        # Every voice request at the day's spend cap: dictation and each live talk turn.
        "voice_spend_cap": _refusal(_transcribe(spend_capped=True)),
        # The user's own day's ceiling (Pro $5): theirs alone, said as their limit.
        "user_spend_cap": _refusal(_transcribe(user_capped=True)),
        # Voice input off: the dictation mint's code, said before a clip is recorded.
        "dictation_not_available": _refusal(
            _transcribe(settings=Settings(speech_transcription_enabled=False))
        ),
        # The provider gave no transcript: the recording failed, not Recall.
        "dictation_upstream_failed": _refusal(_transcribe(transcript=None)),
        # Live talk's refusals, each its socket's error frame for a turn (``live_socket``).
        "live_talk_minutes_used": _live_talk(minutes_used=True),
        "live_talk_rate_limited": _live_talk(rate_limited=True),
        "live_talk_spend_cap": _live_talk(spend_capped=True),
        "live_talk_not_available": _live_talk(settings=Settings(speech_live_talk_enabled=False)),
        # The paywall opens for this code only; consent opens the consent step instead.
        "live_talk_not_in_plan": _live_talk(plan="free"),
        "live_talk_consent_required": _live_talk(consented=False),
        "memory_spend_cap": _refusal(_memory_instruct(spend_capped=True)),
        "memory_busy": _refusal(_memory_instruct()),
        "memory_rate_limited": _refusal(_memory_instruct(allowed=False)),
        # A fact edited down to no words: its own line, never "try again".
        "memory_empty": _refusal(_memory_edited_to_nothing()),
        "export_busy": _refusal(_export_busy()),
        "image_daily_limit": _refusal(_generate("daily_limit")),
        "image_content_blocked": _refusal(_generate("content_blocked")),
        "image_spend_cap": _refusal(_generate("spend_cap")),
        "image_upstream_failed": _refusal(_generate("upstream_failed")),
        "image_not_available": _refusal(_generate("not_available")),
        "image_invalid": _refusal(_generate("invalid")),
        # A forced update: the phone shows only "Update Raylem", with its store's link.
        "update_required": _refusal(_too_old_build()),
        **_sign_in_bodies(),
    }


@pytest.mark.usefixtures("consent_enforced")
def test_the_fixture_is_what_the_api_sends() -> None:
    bodies = _bodies()
    if os.environ.get("UPDATE_ERROR_CODES"):
        FIXTURE.write_text(json.dumps(bodies, indent=1, ensure_ascii=False) + "\n")
    assert json.loads(FIXTURE.read_text()) == bodies


def test_every_refusal_in_the_fixture_names_a_code() -> None:
    for name, refusal in json.loads(FIXTURE.read_text()).items():
        assert refusal["status"] >= 400, name
        if refusal["status"] != 422:  # FastAPI's validation body: a list of errors
            assert refusal["detail"]["code"] and refusal["detail"]["message"], name
