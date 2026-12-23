from string import Formatter
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest

from app.core.config import Settings
from app.core.validation import LOCALE_NAMES
from app.gateways import email_gateway
from app.modules.notifications import transactional_email as tx_email
from app.modules.notifications.email_copy import GREETINGS, RECEIPT_LINES, TEMPLATES
from app.tests.fakes import redis_mock

_SENT = email_gateway.EmailResult(email_gateway.EmailOutcome.SENT)


async def _sent(settings: Settings, **message: Any) -> bool:
    """Whether the gateway sent ``message`` (``deliver_email``'s outcome)."""
    return (await email_gateway.deliver_email(settings, **message)).sent


def _user(*, email="user@test.local", name="Ada", locale=None):
    user = MagicMock()
    user.id = uuid4()
    user.email = email
    user.name = name
    user.locale = locale
    return user


def test_build_welcome_uses_name_and_en_default():
    user = _user(name="Ada", locale="en")
    subject, html, text = tx_email.build_welcome(user)
    assert subject == "Welcome to Raylem"
    assert "Ada" in text
    assert "Ada" in html


def test_build_welcome_falls_back_to_greeting_when_no_name():
    user = _user(name="", locale="en")
    _, _, text = tx_email.build_welcome(user)
    assert "Hi there" in text


def test_build_welcome_uses_locale_template():
    user = _user(name="Ada", locale="es")
    subject, _html, text = tx_email.build_welcome(user)
    assert "Bienvenido" in subject
    assert "Ada" in text
    assert "Hola" in text


@pytest.mark.parametrize("kind", sorted(TEMPLATES))
@pytest.mark.parametrize("locale", sorted(LOCALE_NAMES))
def test_every_app_language_has_its_own_email(kind: str, locale: str) -> None:
    """Each app language writes its own copy of every email, with English's placeholders
    (Hindi and Amharic fell back to English, 2026-11-20)."""
    copy = TEMPLATES[kind][locale]
    english = TEMPLATES[kind]["en"]
    for part in ("subject", "text", "html"):
        assert _placeholders(copy[part]) == _placeholders(english[part]), (locale, part)
    if locale != "en":
        assert copy["text"] != english["text"]


@pytest.mark.parametrize("locale", sorted(LOCALE_NAMES))
def test_every_app_language_greets_and_writes_a_receipt(locale: str) -> None:
    assert set(GREETINGS[locale]) == set(GREETINGS["en"])
    assert set(RECEIPT_LINES[locale]) == set(RECEIPT_LINES["en"])
    if locale != "en":
        for key, line in RECEIPT_LINES[locale].items():
            assert line != RECEIPT_LINES["en"][key], (locale, key)
        assert GREETINGS[locale]["unnamed"] != GREETINGS["en"]["unnamed"]


@pytest.mark.parametrize("locale", sorted(LOCALE_NAMES))
def test_no_email_speaks_english_in_another_language(locale: str) -> None:
    """A user with no name got "Hola there" (2026-11-25); a receipt said "Event: RENEWAL"."""
    if locale == "en":
        return
    user = _user(name="", locale=locale)
    emails = [
        tx_email.build_welcome(user),
        tx_email.build_receipt(
            user,
            event_type="RENEWAL",
            store="app_store",
            expiration="2026-08-01T00:00:00+00:00",
        ),
    ]
    for subject, html, text in emails:
        for part in (subject, html, text):
            for english in ("there", "Event:", "Store:", "Renews:", "Open Raylem", "Hi "):
                assert english not in part, (locale, english)
            assert "RENEWAL" not in part and "app_store" not in part


@pytest.mark.parametrize("locale", ["es", "fr", "pt", "ru", "tr"])
def test_the_welcome_offers_no_learning_project(locale: str) -> None:
    """The learning projects were removed (migration 0106); five welcomes still offered one."""
    _, html, text = tx_email.build_welcome(_user(locale=locale))
    for word in ("aprendizaje", "apprentissage", "aprendizado", "учебный", "öğrenme"):
        assert word not in text and word not in html


def _placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(template) if name}


def test_build_welcome_uses_the_hindi_template():
    subject, _, text = tx_email.build_welcome(_user(name="Ada", locale="hi"))
    assert subject == "Raylem में आपका स्वागत है"
    assert "नमस्ते Ada" in text


def test_build_receipt_uses_locale_template():
    user = _user(name="Bo", locale="fr")
    subject, _html, text = tx_email.build_receipt(user, event_type="INITIAL_PURCHASE")
    assert "reçu" in subject.lower()
    assert "Bonjour" in text


def test_build_welcome_escapes_the_name_in_html_only():
    """A name with a tag would be live markup in the recipient's mail client; the text
    variant is plain text and stays as written."""
    _, html, text = tx_email.build_welcome(_user(name="<b>Ada</b>", locale="en"))
    assert "<b>Ada</b>" not in html
    assert "&lt;b&gt;Ada&lt;/b&gt;" in html
    assert "<b>Ada</b>" in text


def test_build_receipt_includes_event_and_optional_fields():
    user = _user(name="Bo", locale="en")
    subject, html, text = tx_email.build_receipt(
        user,
        event_type="INITIAL_PURCHASE",
        store="app_store",
        expiration="2026-08-01T00:00:00+00:00",
    )
    assert subject == "Your Raylem receipt"
    assert "Your Raylem Pro subscription has started.\n" in text
    assert "Bought through: App Store\n" in text
    assert "Renews on: 2026-08-01\n" in text
    assert "Your Raylem Pro subscription has started.<br/>" in html
    for raw in ("INITIAL_PURCHASE", "app_store", "T00:00:00"):
        assert raw not in text and raw not in html


def test_build_receipt_without_optional_fields_does_not_render_placeholders():
    user = _user(name="Bo", locale="en")
    _, _, text = tx_email.build_receipt(user, event_type="RENEWAL")
    assert "Your Raylem Pro subscription has renewed." in text
    # No store or renewal line when not provided.
    assert "Renews" not in text and "Bought" not in text
    assert "{" not in text


def test_a_receipt_names_no_event_or_store_it_does_not_know():
    """event_type and store come from RevenueCat webhook data: an unknown one is said in
    general words, never echoed into the email (nor its markup)."""
    user = _user(name="Bo", locale="es")
    _, html, text = tx_email.build_receipt(
        user,
        event_type="<script>alert(1)</script>",
        store="<b>evil</b>",
        expiration="not a date",
    )
    assert "Tu suscripción a Raylem Pro está activa." in text
    for part in (html, text):
        assert "script" not in part and "evil" not in part and "not a date" not in part
    assert "<br/>" in html


@pytest.mark.asyncio
async def test_send_welcome_dispatches_via_gateway():
    settings = Settings()
    user = _user(name="Ada", locale="en")
    with patch.object(email_gateway, "deliver_email", AsyncMock(return_value=_SENT)) as mocked:
        result = await tx_email.send_welcome(settings, user)
    assert result is _SENT
    assert mocked.await_count == 1
    kwargs = mocked.await_args.kwargs
    assert kwargs["to"] == "user@test.local"
    assert kwargs["subject"] == "Welcome to Raylem"
    assert "Ada" in kwargs["text"]
    # A retry after a timeout the provider had already taken mails nothing twice.
    assert kwargs["idempotency_key"] == f"welcome:{user.id}"


@pytest.mark.asyncio
async def test_send_purchase_receipt_dispatches_via_gateway():
    settings = Settings()
    user = _user(name="Bo", locale="en")
    with patch.object(email_gateway, "deliver_email", AsyncMock(return_value=_SENT)) as mocked:
        result = await tx_email.send_purchase_receipt(
            settings, user, event_type="RENEWAL", store="app_store"
        )
    assert result is _SENT
    kwargs = mocked.await_args.kwargs
    assert kwargs["idempotency_key"].startswith(f"receipt:{user.id}:RENEWAL:")
    assert kwargs["subject"] == "Your Raylem receipt"
    assert "has renewed" in kwargs["text"]


@pytest.mark.asyncio
async def test_gateway_mock_path_logs_when_no_key(caplog):
    settings = Settings()  # no resend_api_key by default
    assert email_gateway.is_configured(settings) is False
    with caplog.at_level("INFO", logger="app.gateways.email_gateway"):
        ok = await _sent(settings, to="alice@example.com", subject="s", html="<p/>", text="t")
    assert ok is True
    joined = " ".join(caplog.messages)
    assert "alice@example.com" not in joined
    assert "*@example.com" in joined


@pytest.mark.asyncio
async def test_gateway_failure_log_omits_full_recipient(monkeypatch, caplog):
    settings = Settings(resend_api_key="rk_test")

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **kw):
            raise RuntimeError("network down")

    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    with caplog.at_level("ERROR", logger="app.gateways.email_gateway"):
        ok = await _sent(settings, to="bob@secret.example", subject="Hi", html="<p/>", text="t")
    assert ok is False
    joined = " ".join(caplog.messages)
    assert "bob@secret.example" not in joined
    assert "*@secret.example" in joined


@pytest.mark.asyncio
async def test_gateway_skips_when_disabled():
    settings = Settings(email_enabled=False)
    ok = await _sent(settings, to="x@y.com", subject="s", html="<p/>", text="t")
    assert ok is False


@pytest.mark.asyncio
async def test_gateway_skips_empty_recipient():
    settings = Settings()
    ok = await _sent(settings, to="   ", subject="s", html="<p/>", text="t")
    assert ok is False


@pytest.mark.asyncio
async def test_gateway_real_path_posts_to_resend(monkeypatch):
    settings = Settings(resend_api_key="rk_test", email_from="Recall <noreply@recall.app>")
    assert email_gateway.is_configured(settings) is True

    captured: dict = {}

    class FakeResp:
        status_code = 200

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json, headers, **kwargs):
            captured["url"] = url
            captured["json"] = json
            captured["headers"] = headers
            return FakeResp()

    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    ok = await _sent(settings, to="a@b.com", subject="Hi", html="<p>Hi</p>", text="Hi")
    assert ok is True
    # The literal: a typo in the gateway's constant would send nothing (review of #3199).
    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["headers"]["Authorization"] == "Bearer rk_test"
    assert captured["json"]["to"] == "a@b.com"
    assert captured["json"]["from"] == "Recall <noreply@recall.app>"


@pytest.mark.asyncio
async def test_gateway_real_path_swallows_errors(monkeypatch):
    settings = Settings(resend_api_key="rk_test")

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **kw):
            raise RuntimeError("network down")

    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    # Must not raise.
    ok = await _sent(settings, to="a@b.com", subject="Hi", html="<p/>", text="t")
    assert ok is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error, maybe_delivered",
    [
        (httpx.ConnectError("refused"), False),
        (httpx.ConnectTimeout("slow"), False),
        (httpx.ReadTimeout("no answer"), True),
        (httpx.RemoteProtocolError("closed"), True),
    ],
)
async def test_gateway_says_when_a_lost_answer_may_hide_a_send(monkeypatch, error, maybe_delivered):
    """Resend may have taken a message whose answer was lost; never one it was not sent."""

    class FakeClient:
        async def post(self, *a, **kw):
            raise error

    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    result = await email_gateway.deliver_email(
        Settings(resend_api_key="rk_test"), to="a@b.com", subject="Hi", html="<p/>", text="t"
    )
    assert result.outcome is email_gateway.EmailOutcome.RETRY
    assert result.maybe_delivered is maybe_delivered


# The client's timeout is per phase: a slow connect and a slow read took twice the deadline
# (review of #3199). The whole call is bounded, and its end may hide a send.
@pytest.mark.asyncio
async def test_gateway_bounds_the_whole_call(monkeypatch):
    import asyncio

    class FakeClient:
        async def post(self, *a, **kw):
            await asyncio.sleep(3600)

    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    monkeypatch.setattr(email_gateway, "RESEND_TIMEOUT_SECONDS", 0.05)
    result = await asyncio.wait_for(
        email_gateway.deliver_email(
            Settings(resend_api_key="rk_test"), to="a@b.com", subject="Hi", html="<p/>", text="t"
        ),
        timeout=5,
    )
    assert result.outcome is email_gateway.EmailOutcome.RETRY
    assert result.maybe_delivered is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, headers, outcome",
    [
        (200, {}, email_gateway.EmailOutcome.SENT),
        (409, {}, email_gateway.EmailOutcome.SENT),  # already sent under its key
        (429, {"Retry-After": "30"}, email_gateway.EmailOutcome.RETRY),
        (500, {}, email_gateway.EmailOutcome.RETRY),
        (503, {}, email_gateway.EmailOutcome.RETRY),
        (422, {}, email_gateway.EmailOutcome.REJECTED),  # a bad address
    ],
)
async def test_deliver_email_says_what_became_of_the_send(monkeypatch, status, headers, outcome):
    import httpx

    settings = Settings(resend_api_key="rk_test")
    sent_headers: dict = {}

    class FakeClient:
        async def post(self, url, json, headers, **kwargs):
            sent_headers.update(headers)
            return httpx.Response(status, headers=response_headers)

    response_headers = headers
    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    result = await email_gateway.deliver_email(
        settings,
        to="a@b.com",
        subject="Hi",
        html="<p/>",
        text="t",
        idempotency_key="todo-reminder/abc:123",
    )
    assert result.outcome == outcome
    assert sent_headers["Idempotency-Key"] == "todo-reminder/abc:123"


@pytest.mark.asyncio
async def test_deliver_email_without_a_key_sends_no_idempotency_header(monkeypatch):
    import httpx

    sent_headers: dict = {}

    class FakeClient:
        async def post(self, url, json, headers, **kwargs):
            sent_headers.update(headers)
            return httpx.Response(200)

    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    result = await email_gateway.deliver_email(
        Settings(resend_api_key="rk_test"), to="a@b.com", subject="Hi", html="<p/>", text="t"
    )
    assert result.sent
    assert "Idempotency-Key" not in sent_headers


@pytest.mark.asyncio
async def test_deliver_email_network_failure_is_retry(monkeypatch):
    class FakeClient:
        async def post(self, *a, **kw):
            raise TimeoutError("read timeout")

    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    result = await email_gateway.deliver_email(
        Settings(resend_api_key="rk_test"), to="a@b.com", subject="Hi", html="<p/>", text="t"
    )
    assert result.outcome is email_gateway.EmailOutcome.RETRY


# ── job enqueue + handler ─────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_enqueue_welcome_email_xadds_to_jobs_stream():
    import fakeredis.aioredis

    from app.core import jobs
    from app.modules.notifications import enqueue_welcome_email

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    uid = uuid4()
    await enqueue_welcome_email(redis, uid)
    entries = await redis.xrange(jobs.JOBS_STREAM)
    assert len(entries) == 1
    _, fields = entries[0]
    import json

    payload = json.loads(fields["payload"])
    assert fields["type"] == "transactional_email"
    assert fields["dedupe_key"] == f"welcome:{uid}"
    assert payload == {"kind": "welcome", "user_id": str(uid)}


@pytest.mark.asyncio
async def test_enqueue_purchase_receipt_payload_shape():
    import json

    import fakeredis.aioredis

    from app.core import jobs
    from app.modules.notifications import enqueue_purchase_receipt

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    uid = uuid4()
    await enqueue_purchase_receipt(
        redis,
        uid,
        event_type="RENEWAL",
        store="app_store",
        product_id="recall.pro.monthly",
        expiration="2026-08-01T00:00:00+00:00",
    )
    entries = await redis.xrange(jobs.JOBS_STREAM)
    _, fields = entries[0]
    payload = json.loads(fields["payload"])
    assert payload["kind"] == "receipt"
    assert payload["event_type"] == "RENEWAL"
    assert payload["store"] == "app_store"
    assert payload["user_id"] == str(uid)
    assert fields["dedupe_key"] == f"receipt:{uid}:RENEWAL:recall.pro.monthly"


@pytest.mark.asyncio
async def test_handle_transactional_email_welcome_dispatches():
    from app.background import handlers as job_handlers

    uid = uuid4()
    user = _user(name="Ada", locale="en")

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    settings = Settings()

    with (
        patch("app.background.handlers.SessionLocal", return_value=FakeSession()),
        patch("app.repositories.users.get_by_id", AsyncMock(return_value=user)),
        patch.object(tx_email, "send_welcome", AsyncMock(return_value=_SENT)) as send,
    ):
        await job_handlers._handle_transactional_email(
            settings, {"kind": "welcome", "user_id": str(uid)}
        )
    send.assert_awaited_once_with(settings, user)


@pytest.mark.asyncio
async def test_handle_transactional_email_receipt_dispatches():
    from app.background import handlers as job_handlers

    uid = uuid4()
    user = _user(name="Bo", locale="en")

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    settings = Settings()

    with (
        patch("app.background.handlers.SessionLocal", return_value=FakeSession()),
        patch("app.repositories.users.get_by_id", AsyncMock(return_value=user)),
        patch.object(tx_email, "send_purchase_receipt", AsyncMock(return_value=_SENT)) as send,
    ):
        await job_handlers._handle_transactional_email(
            settings,
            {
                "kind": "receipt",
                "user_id": str(uid),
                "event_type": "RENEWAL",
                "store": "app_store",
                "product_id": "p",
                "expiration": "2026-08-01T00:00:00+00:00",
            },
        )
    send.assert_awaited_once()
    kwargs = send.await_args.kwargs
    assert kwargs["event_type"] == "RENEWAL"
    assert kwargs["store"] == "app_store"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["welcome", "receipt"])
@pytest.mark.parametrize(
    ("outcome", "retried"),
    [
        (email_gateway.EmailOutcome.RETRY, True),
        (email_gateway.EmailOutcome.SENT, False),
        (email_gateway.EmailOutcome.REJECTED, False),
        (email_gateway.EmailOutcome.SKIPPED, False),
    ],
)
async def test_a_welcome_or_receipt_not_sent_is_retried(kind, outcome, retried):
    """A timeout, 429 or 5xx ended the job as done: the gateway never raises, so nothing
    retried the email (audit, 2026-11-25). Only a send a later try may deliver raises."""
    from app.background import handlers as job_handlers

    user = _user()

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    sender = "send_welcome" if kind == "welcome" else "send_purchase_receipt"
    result = email_gateway.EmailResult(outcome)
    with (
        patch("app.background.handlers.SessionLocal", return_value=FakeSession()),
        patch("app.repositories.users.get_by_id", AsyncMock(return_value=user)),
        patch.object(tx_email, sender, AsyncMock(return_value=result)),
    ):
        handled = job_handlers._handle_transactional_email(
            Settings(), {"kind": kind, "user_id": str(uuid4()), "event_type": "RENEWAL"}
        )
        if retried:
            with pytest.raises(tx_email.EmailNotSentError):
                await handled
        else:
            await handled


@pytest.mark.asyncio
async def test_handle_transactional_email_unknown_kind_discards():
    from app.background import handlers as job_handlers
    from app.core.jobs import JobDiscardError

    uid = uuid4()
    user = _user()

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    with (
        patch("app.background.handlers.SessionLocal", return_value=FakeSession()),
        patch("app.repositories.users.get_by_id", AsyncMock(return_value=user)),
        patch.object(tx_email, "send_welcome", AsyncMock()) as send_w,
        patch.object(tx_email, "send_purchase_receipt", AsyncMock()) as send_r,
    ):
        with pytest.raises(JobDiscardError):
            await job_handlers._handle_transactional_email(
                Settings(), {"kind": "bogus", "user_id": str(uid)}
            )
    send_w.assert_not_awaited()
    send_r.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_transactional_email_missing_user_discards():
    from app.background import handlers as job_handlers
    from app.core.jobs import JobDiscardError

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    with (
        patch("app.background.handlers.SessionLocal", return_value=FakeSession()),
        patch("app.repositories.users.get_by_id", AsyncMock(return_value=None)),
        patch.object(tx_email, "send_welcome", AsyncMock()) as send,
    ):
        with pytest.raises(JobDiscardError):
            await job_handlers._handle_transactional_email(
                Settings(), {"kind": "welcome", "user_id": str(uuid4())}
            )
    send.assert_not_awaited()


# ── auth signup enqueues welcome ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_login_dev_enqueues_welcome_for_new_user():
    from app.models.schemas import UserOut
    from app.modules.account import service as auth_service

    settings = Settings(dev_auth_enabled=True, jwt_secret="test-secret-long-enough-32-chars!!")
    redis = redis_mock()
    fake_user_out = UserOut(
        id=uuid4(),
        email="dev@test.local",
        name="Dev",
        avatar_url=None,
        default_model="auto",
        memory_enabled=True,
        created_at="2024-01-01T00:00:00",
    )

    with (
        patch(
            "app.modules.account.service.users_repo.get_by_google_sub", AsyncMock(return_value=None)
        ),
        patch(
            "app.modules.account.service.users_repo.create",
            AsyncMock(return_value=MagicMock(id=uuid4())),
        ),
        patch(
            "app.modules.account.service.tokens_service.issue_token_pair",
            AsyncMock(return_value=("tok", "refresh")),
        ),
        patch("app.modules.account.service.UserOut.model_validate", return_value=fake_user_out),
        patch("app.modules.account.service.enqueue_welcome_email", AsyncMock()) as enq,
    ):
        await auth_service.login_dev(
            AsyncMock(), settings, email="dev@test.local", name="Dev", redis=redis
        )
    enq.assert_awaited_once()


@pytest.mark.asyncio
async def test_login_dev_does_not_enqueue_for_existing_user():
    from app.models.schemas import UserOut
    from app.modules.account import service as auth_service

    settings = Settings(dev_auth_enabled=True, jwt_secret="test-secret-long-enough-32-chars!!")
    redis = redis_mock()
    existing = MagicMock(id=uuid4())
    fake_user_out = UserOut(
        id=uuid4(),
        email="dev@test.local",
        name="Dev",
        avatar_url=None,
        default_model="auto",
        memory_enabled=True,
        created_at="2024-01-01T00:00:00",
    )

    with (
        patch(
            "app.modules.account.service.users_repo.get_by_google_sub",
            AsyncMock(return_value=existing),
        ),
        patch(
            "app.modules.account.service.tokens_service.issue_token_pair",
            AsyncMock(return_value=("tok", "refresh")),
        ),
        patch("app.modules.account.service.UserOut.model_validate", return_value=fake_user_out),
        patch("app.modules.account.service.enqueue_welcome_email", AsyncMock()) as enq,
    ):
        await auth_service.login_dev(
            AsyncMock(), settings, email="dev@test.local", name="Dev", redis=redis
        )
    enq.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_dev_refreshes_name_on_relogin():
    from app.models.schemas import UserOut
    from app.modules.account import service as auth_service

    settings = Settings(dev_auth_enabled=True, jwt_secret="test-secret-long-enough-32-chars!!")
    redis = redis_mock()
    existing = MagicMock(id=uuid4())
    existing.name = "Dev User"
    fake_user_out = UserOut(
        id=uuid4(),
        email="dev@test.local",
        name="Bini",
        avatar_url=None,
        default_model="auto",
        memory_enabled=True,
        created_at="2024-01-01T00:00:00",
    )

    with (
        patch(
            "app.modules.account.service.users_repo.get_by_google_sub",
            AsyncMock(return_value=existing),
        ),
        patch(
            "app.modules.account.service.users_repo.update", AsyncMock(return_value=existing)
        ) as update,
        patch(
            "app.modules.account.service.tokens_service.issue_token_pair",
            AsyncMock(return_value=("tok", "refresh")),
        ),
        patch("app.modules.account.service.UserOut.model_validate", return_value=fake_user_out),
        patch("app.modules.account.service.enqueue_welcome_email", AsyncMock()),
    ):
        session = AsyncMock()
        await auth_service.login_dev(
            session, settings, email="dev@test.local", name="Bini", redis=redis
        )
    update.assert_awaited_once_with(session, existing, name="Bini")


@pytest.mark.asyncio
async def test_login_dev_keeps_name_when_unchanged():
    from app.models.schemas import UserOut
    from app.modules.account import service as auth_service

    settings = Settings(dev_auth_enabled=True, jwt_secret="test-secret-long-enough-32-chars!!")
    redis = redis_mock()
    existing = MagicMock(id=uuid4())
    existing.name = "Bini"
    fake_user_out = UserOut(
        id=uuid4(),
        email="dev@test.local",
        name="Bini",
        avatar_url=None,
        default_model="auto",
        memory_enabled=True,
        created_at="2024-01-01T00:00:00",
    )

    with (
        patch(
            "app.modules.account.service.users_repo.get_by_google_sub",
            AsyncMock(return_value=existing),
        ),
        patch(
            "app.modules.account.service.users_repo.update", AsyncMock(return_value=existing)
        ) as update,
        patch(
            "app.modules.account.service.tokens_service.issue_token_pair",
            AsyncMock(return_value=("tok", "refresh")),
        ),
        patch("app.modules.account.service.UserOut.model_validate", return_value=fake_user_out),
        patch("app.modules.account.service.enqueue_welcome_email", AsyncMock()),
    ):
        await auth_service.login_dev(
            AsyncMock(), settings, email="dev@test.local", name="Bini", redis=redis
        )
    update.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_dev_skips_enqueue_when_email_disabled():
    from app.models.schemas import UserOut
    from app.modules.account import service as auth_service

    settings = Settings(
        dev_auth_enabled=True,
        email_enabled=False,
        jwt_secret="test-secret-long-enough-32-chars!!",
    )
    redis = redis_mock()
    fake_user_out = UserOut(
        id=uuid4(),
        email="dev@test.local",
        name="Dev",
        avatar_url=None,
        default_model="auto",
        memory_enabled=True,
        created_at="2024-01-01T00:00:00",
    )

    with (
        patch(
            "app.modules.account.service.users_repo.get_by_google_sub", AsyncMock(return_value=None)
        ),
        patch(
            "app.modules.account.service.users_repo.create",
            AsyncMock(return_value=MagicMock(id=uuid4())),
        ),
        patch(
            "app.modules.account.service.tokens_service.issue_token_pair",
            AsyncMock(return_value=("tok", "refresh")),
        ),
        patch("app.modules.account.service.UserOut.model_validate", return_value=fake_user_out),
        patch("app.modules.account.service.enqueue_welcome_email", AsyncMock()) as enq,
    ):
        await auth_service.login_dev(
            AsyncMock(), settings, email="dev@test.local", name="Dev", redis=redis
        )
    enq.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status, body, outcome",
    [
        # Our account or sender: every message gets this until it is fixed, so it waits.
        (401, {"name": "missing_api_key", "message": "Missing API key"}, "retry"),
        (403, {"name": "invalid_api_key", "message": "API key is invalid"}, "retry"),
        (403, {"name": "validation_error", "message": "The x.com domain is not verified"}, "retry"),
        (404, {"name": "not_found", "message": "The requested endpoint does not exist"}, "retry"),
        (422, {"name": "invalid_from_address", "message": "Invalid from"}, "retry"),
        (422, {"name": "validation_error", "message": "Invalid `from` field."}, "retry"),
        (403, None, "retry"),
        # This message: sent again, it gets the same answer.
        (422, {"name": "validation_error", "message": "Invalid `to` field."}, "rejected"),
        (400, {"name": "validation_error", "message": "Invalid `to` field."}, "rejected"),
        (422, None, "rejected"),
    ],
)
async def test_an_account_or_sender_refusal_is_retried_not_given_up(
    monkeypatch, caplog, status, body, outcome
):
    import logging

    import httpx

    class FakeClient:
        async def post(self, url, json, headers, **kwargs):
            if body is None:
                return httpx.Response(status, text="<html>")
            return httpx.Response(status, json={"statusCode": status, **body})

    monkeypatch.setattr(
        "app.gateways.email_gateway.get_pooled_client", lambda *_a, **_kw: FakeClient()
    )
    with caplog.at_level(logging.ERROR, logger="app.gateways.email_gateway"):
        result = await email_gateway.deliver_email(
            Settings(resend_api_key="rk_test"), to="a@b.com", subject="Hi", html="<p/>", text="t"
        )
    assert result.outcome == outcome
    assert any(record.levelno == logging.ERROR for record in caplog.records)


def test_a_renewal_is_dated_on_the_users_own_clock() -> None:
    """02:00 UTC on 1 August is 31 July in Los Angeles (review, #2591)."""
    user = _user(name="Bo", locale="en")
    user.timezone = "America/Los_Angeles"
    _, _, text = tx_email.build_receipt(
        user, event_type="RENEWAL", expiration="2026-08-01T02:00:00+00:00"
    )
    assert "Renews on: 2026-07-31" in text
    user.timezone = "Europe/Berlin"
    _, _, text = tx_email.build_receipt(
        user, event_type="RENEWAL", expiration="2026-08-01T02:00:00+00:00"
    )
    assert "Renews on: 2026-08-01" in text


@pytest.mark.parametrize("part", ["text", "html"])
def test_the_welcome_pitches_a_learning_app_not_a_memory_chat(part: str) -> None:
    """Owner, 2026-11-30: Raylem is a learning app that helps with everything; memory is a
    feature, never the pitch. English is the source every locale translates."""
    copy = TEMPLATES["welcome"]["en"][part]
    assert "learn anything" in copy
    assert "homework" in copy
    for old in ("remembers", "Tell Raylem about yourself", "jot down reminders"):
        assert old not in copy
    for locale, kinds in TEMPLATES["welcome"].items():
        assert "remembers what" not in kinds[part], locale
