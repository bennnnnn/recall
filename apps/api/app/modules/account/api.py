from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse, StreamingResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.delete_confirmation import require_delete_confirmation
from app.core.deps import (
    get_current_user,
    get_redis,
    get_settings_dep,
)
from app.core.dev_guards import is_loopback_ip, require_dev_privilege_access
from app.core.etag import conditional_json
from app.core.rate_limit import allow_request_unless_down
from app.core.redis_lock import acquire_lock, release_lock
from app.exceptions import AuthenticationError, DomainError, RateLimitedError
from app.models.orm import User
from app.models.schemas import (
    AccountDeleteRequest,
    AppleAuthRequest,
    AuthResponse,
    AuthSessionListOut,
    AuthSessionOut,
    DevAuthRequest,
    EmailAuthRequest,
    EmailCodeAuthRequest,
    EmailCodeStartOut,
    EmailCodeStartRequest,
    EmailSignUpRequest,
    GoogleAuthRequest,
    LogoutRequest,
    RefreshRequest,
    UserOut,
    UserUpdate,
)
from app.modules.account import (
    email_code,
    refresh_limit,
    review_login,
    signin_limit,
    signin_refusals,
)
from app.modules.account import export as export_service
from app.modules.account import lifecycle as account_lifecycle
from app.modules.account import profile as profile_service
from app.modules.account import service as auth_service
from app.modules.account import tokens as tokens_service
from app.modules.account import web_session as web_session
from app.modules.billing import subscription as subscription_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/google", response_model=AuthResponse)
async def google_login(
    body: GoogleAuthRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> JSONResponse:
    with signin_refusals.refusals():
        # A per-IP backstop before the token is verified; per identity once it is (signin_limit).
        if not await signin_limit.address_allowed(redis, request, settings):
            raise signin_limit.SignInLimitedError()
        auth = await auth_service.login_with_google(
            session,
            settings,
            body.id_token,
            redis,
            device_label=body.device_label,
            platform=body.platform,
            ai_data_consent=body.ai_data_consent,
            locale=body.locale,
        )
    return web_session.auth_json_response(request, settings, auth)


@router.post("/apple", response_model=AuthResponse)
async def apple_login(
    body: AppleAuthRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> JSONResponse:
    with signin_refusals.refusals():
        if not await signin_limit.address_allowed(redis, request, settings):
            raise signin_limit.SignInLimitedError()
        auth = await auth_service.login_with_apple(
            session,
            settings,
            body.id_token,
            redis,
            name=body.name,
            nonce=body.nonce,
            device_label=body.device_label,
            platform=body.platform,
            ai_data_consent=body.ai_data_consent,
            locale=body.locale,
        )
    return web_session.auth_json_response(request, settings, auth)


@router.post("/dev", response_model=AuthResponse)
async def dev_login(
    body: DevAuthRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> JSONResponse:
    if not settings.dev_auth_enabled:
        raise signin_refusals.dev_disabled()
    with signin_refusals.refusals():
        # Dev auth bypasses provider token verification, so without a limit a
        # single client can mint arbitrary accounts or credential-stuff when dev
        # auth is on.
        if not await signin_limit.dev_address_allowed(redis, request, settings):
            raise signin_limit.SignInLimitedError()
        # Fail-closed against a dev config accidentally exposed on a public host:
        # refuse non-loopback callers unless the operator explicitly opted in with
        # DEV_AUTH_ALLOW_REMOTE. Use the raw TCP peer — not client_ip() — so a
        # spoofed Fly-Client-IP / X-Forwarded-For of 127.0.0.1 cannot bypass the
        # guard behind a pass-through proxy.
        peer = request.client.host if request.client is not None else ""
        if not settings.dev_auth_allow_remote and not is_loopback_ip(peer):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        auth = await auth_service.login_dev(
            session,
            settings,
            email=body.email,
            name=body.name,
            redis=redis,
            device_label=body.device_label,
            platform=body.platform,
            ai_data_consent=body.ai_data_consent,
            locale=body.locale,
        )
    return web_session.auth_json_response(request, settings, auth)


@router.post("/email/start", response_model=EmailCodeStartOut)
async def email_code_start(
    body: EmailCodeStartRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> EmailCodeStartOut:
    """A forgotten password's first step (``email_code.py``): a code to the account at the
    address, or the no-account email; the same answer either way."""
    if review_login.is_review_address(settings, body.email):
        # Before any send is counted: the review address is sent nothing.
        return EmailCodeStartOut(sent=False)
    address = email_code.normal_address(body.email)
    with signin_refusals.refusals():
        allowed = await signin_limit.code_send_allowed(redis, request, settings, address)
        if allowed.verdict == "refused":
            raise signin_refusals.code_limited(allowed.wait)
        if allowed.verdict in ("recent", "busy") and await email_code.has_live_code(
            redis, settings, address
        ):
            # A second start within the minute (Continue again after closing the sheet), or
            # past the address's hour while its last code still works: that code stands, and
            # the phone asks for it. Past the hour with none live, a code is sent: whoever
            # starts for an address cannot keep its owner from one (review of #3199).
            return EmailCodeStartOut(sent=False)
        if allowed.verdict == "recent":
            # Within the minute with no code live (just used, or burned by wrong tries): the
            # phone is told to wait out the minute, never to use a code that ends.
            raise signin_refusals.rate_limited(allowed.wait)
        try:
            await email_code.start(session, redis, settings, body.email, body.locale)
        except (email_code.AddressRefusedError, email_code.CodeMaybeSentError):
            # Refused for the address: its minute given back, so Continue again is refused
            # again rather than told a code was sent. Or the email may have gone out (the
            # provider's answer was lost): its code is kept, the hour stays spent and Send
            # new code can still be asked at once (review of #3199).
            await signin_limit.code_send_refund(redis, settings, address, minute_only=True)
            raise
        except Exception:
            # Nothing reached the inbox (the provider failed, or the store or database before
            # it; a store failure after the send is not raised): the next start may send at once.
            await signin_limit.code_send_refund(redis, settings, address)
            raise
    return EmailCodeStartOut(sent=True)


@router.post("/email/code", response_model=AuthResponse)
async def email_password_reset(
    body: EmailCodeAuthRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> JSONResponse:
    """A forgotten password's last step: the emailed code sets the new one and signs in."""
    with signin_refusals.refusals():
        if not await signin_limit.address_allowed(redis, request, settings):
            raise signin_limit.SignInLimitedError()
        auth = await auth_service.reset_password(
            session,
            settings,
            redis,
            email=body.email,
            code=body.code,
            password=body.password.get_secret_value(),
            device_label=body.device_label,
            platform=body.platform,
            ai_data_consent=body.ai_data_consent,
            locale=body.locale,
        )
    return web_session.auth_json_response(request, settings, auth)


@router.post("/email/signup", response_model=AuthResponse)
async def email_sign_up(
    body: EmailSignUpRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> JSONResponse:
    with signin_refusals.refusals():
        await signin_limit.require_sign_up(redis, request, settings)
        auth = await auth_service.sign_up_with_email(
            session,
            settings,
            redis,
            email=body.email,
            password=body.password.get_secret_value(),
            device_label=body.device_label,
            platform=body.platform,
            ai_data_consent=body.ai_data_consent,
            locale=body.locale,
        )
    return web_session.auth_json_response(request, settings, auth)


@router.post("/email", response_model=AuthResponse)
async def email_login(
    body: EmailAuthRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> JSONResponse:
    # The store-review address has its own password and limits (review_login.py).
    review = review_login.is_review_address(settings, body.email)
    allowed = (
        signin_limit.review_address_allowed if review else signin_limit.password_address_allowed
    )
    login = auth_service.login_review if review else auth_service.login_with_password
    with signin_refusals.refusals():
        if not await allowed(redis, request, settings):
            raise signin_limit.SignInLimitedError()
        auth = await login(
            session,
            settings,
            redis,
            email=body.email,
            password=body.password.get_secret_value(),
            device_label=body.device_label,
            platform=body.platform,
            ai_data_consent=body.ai_data_consent,
            locale=body.locale,
        )
    return web_session.auth_json_response(request, settings, auth)


@router.get("/me", response_model=UserOut)
async def me(request: Request, user: User = Depends(get_current_user)) -> Response:
    # Read at launch, on returns and on Settings focus: an unchanged account costs a 304
    # (core/etag.py).
    return conditional_json(request, UserOut.model_validate(user))


def _refresh_refused() -> RateLimitedError:
    # Coded: the phone fails every request that needs a refresh with this refusal until
    # the wait ends, and each reader words ``rate_limited`` (the English alone named none).
    return RateLimitedError(
        "Too many refresh attempts. Try again shortly.",
        retry_after_seconds=refresh_limit.WINDOW_SECONDS,
    )


@router.post("/refresh", response_model=AuthResponse)
async def refresh_session(
    body: RefreshRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> JSONResponse:
    # Per account, read from the token, with a looser per-IP backstop (refresh_limit).
    if not await refresh_limit.address_allowed(redis, request, settings):
        raise _refresh_refused()
    cookie_refresh = web_session.cookie_value(request, web_session.REFRESH_COOKIE)
    presented = (body.refresh_token or "").strip() or cookie_refresh
    if not presented:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token",
        )
    if cookie_refresh and not (body.refresh_token or "").strip():
        if not web_session.is_web_origin(request, settings):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing refresh token",
            )
        web_session.require_web_csrf(request)
    # After the web checks: a cross-site post cannot spend an account's refreshes.
    if not await refresh_limit.account_allowed(redis, presented):
        raise _refresh_refused()
    try:
        access_token, refresh_token, user = await tokens_service.refresh_token_pair(
            redis,
            presented,
            session,
            settings,
            device_label=body.device_label,
            platform=body.platform,
        )
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    return web_session.auth_json_response(
        request,
        settings,
        AuthResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            user=user,
        ),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    body: LogoutRequest,
    request: Request,
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
    session: AsyncSession = Depends(get_db),
) -> Response:
    cookie_refresh = web_session.cookie_value(request, web_session.REFRESH_COOKIE)
    refresh_token = body.refresh_token or cookie_refresh
    if cookie_refresh and not body.refresh_token:
        if not web_session.is_web_origin(request, settings):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing refresh token",
            )
        web_session.require_web_csrf(request)
    auth_header = request.headers.get("authorization", "")
    access_token: str | None = None
    if auth_header.lower().startswith("bearer "):
        access_token = auth_header[7:]
    try:
        await account_lifecycle.logout(
            session,
            redis,
            settings,
            access_token=access_token,
            refresh_token=refresh_token,
            expo_push_token=body.expo_push_token,
        )
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    if web_session.is_web_origin(request, settings):
        web_session.clear_web_session_cookies(response, settings)
    return response


def _bearer_access_token(request: Request) -> str | None:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        return token or None
    return None


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _optional_instant(value: object) -> datetime | None:
    """A session record's ISO time; None for none, or for text that is not one."""
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        return None
    return instant if instant.tzinfo is not None else instant.replace(tzinfo=UTC)


def _listed_sessions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """At most ``MAX_SESSIONS_PER_ACCOUNT`` sessions, most recently seen first, this device's
    own always among them. An account from before the cap may hold more until it signs in."""
    cap = tokens_service.MAX_SESSIONS_PER_ACCOUNT
    if len(rows) <= cap:
        return rows
    kept = rows[:cap]
    if not any(row.get("current") for row in kept):
        current = [row for row in rows[cap:] if row.get("current")]
        kept = kept[: cap - len(current)] + current
    return kept


@router.get("/sessions", response_model=AuthSessionListOut)
async def list_sessions(
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> Response:
    access_token = _bearer_access_token(request)
    current_id = (
        tokens_service.session_id_from_access_token(access_token, settings)
        if access_token
        else None
    )
    rows = await tokens_service.list_sessions(redis, user.id, current_session_id=current_id)
    rows = _listed_sessions(rows)
    sessions = [
        AuthSessionOut(
            id=str(row["id"]),
            device_label=_optional_str(row.get("device_label")),
            platform=_optional_str(row.get("platform")),
            created_at=_optional_instant(row.get("created_at")),
            last_seen_at=_optional_instant(row.get("last_seen_at")),
            current=bool(row.get("current")),
        )
        for row in rows
    ]
    # Read on each Security visit: an unchanged list costs a 304 (core/etag.py).
    return conditional_json(request, AuthSessionListOut(sessions=sessions))


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    session_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> None:
    access_token = _bearer_access_token(request)
    current_id = (
        tokens_service.session_id_from_access_token(access_token, settings)
        if access_token
        else None
    )
    try:
        await tokens_service.revoke_session(
            redis,
            user.id,
            session_id,
            current_session_id=current_id,
            settings=settings,
        )
    except tokens_service.CurrentSessionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except tokens_service.SessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    request: Request,
    user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
    session: AsyncSession = Depends(get_db),
) -> Response:
    await account_lifecycle.logout_everywhere(
        session, redis, settings, user.id, access_token=_bearer_access_token(request)
    )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    if web_session.is_web_origin(request, settings):
        web_session.clear_web_session_cookies(response, settings)
    return response


@router.patch("/me", response_model=UserOut)
async def update_me(
    body: UserUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> UserOut:
    now = datetime.now(UTC)
    sent = body.model_dump(exclude_unset=True)
    fields = profile_service.with_location_saved(
        profile_service.with_location_choice(
            profile_service.with_ai_data_consent(sent, now=now), now=now
        ),
        now=now,
        location_on=bool(sent.get("location_enabled", user.location_enabled)),
    )
    try:
        updated = await account_lifecycle.update_account(session, user, fields)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return UserOut.model_validate(updated)


@router.post("/me/pro-dev", response_model=UserOut)
async def dev_upgrade_pro(
    request: Request,
    plan: Literal["pro"] = "pro",
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
) -> UserOut:
    """Dev-only helper to simulate the paid subscription (``?plan=pro``)."""
    require_dev_privilege_access(request, settings, user)
    updated = await account_lifecycle.upgrade_to_pro_for_dev(session, user, plan=plan)
    return UserOut.model_validate(updated)


# Plan syncs one account may ask for: each is a RevenueCat REST call. The phone asks after
# a purchase or restore and when the store reports a change, a few times around a purchase;
# a client in a loop stops here instead of spending the server's RevenueCat budget.
_SUBSCRIPTION_SYNCS_PER_MINUTE = 10
_SUBSCRIPTION_SYNCS_PER_HOUR = 60


async def _require_sync_allowance(redis: Redis, user: User) -> None:
    """Count this sync against the account's minute and hour; 429 past either."""
    limits = (
        (f"rate:billing_sync:min:{user.id}", _SUBSCRIPTION_SYNCS_PER_MINUTE, 60),
        (f"rate:billing_sync:hour:{user.id}", _SUBSCRIPTION_SYNCS_PER_HOUR, 3600),
    )
    for key, limit, window in limits:
        if not await allow_request_unless_down(redis, key, limit=limit, window_seconds=window):
            raise RateLimitedError(
                "Too many plan checks. Try again shortly.", retry_after_seconds=window
            )


@router.post("/me/sync-subscription", response_model=UserOut)
async def sync_subscription(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> UserOut:
    """Refresh plan from RevenueCat after a purchase or restore."""
    if not settings.revenuecat_secret_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Subscriptions are not configured on this server",
        )
    await _require_sync_allowance(redis, user)
    updated = await subscription_service.sync_user_plan_from_revenuecat(session, user, settings)
    return UserOut.model_validate(updated)


# One export at a time per user, and a few an hour: each reads up to a million rows.
_EXPORTS_PER_HOUR = 3
_EXPORT_LOCK_TTL_SECONDS = 600


@router.get("/me/export")
async def export_me(
    user: User = Depends(get_current_user),
    redis: Redis = Depends(get_redis),
) -> StreamingResponse:
    allowed = await allow_request_unless_down(
        redis, f"rate:export:{user.id}", limit=_EXPORTS_PER_HOUR, window_seconds=3600
    )
    lock_key = f"export:running:{user.id}"
    token = await acquire_lock(redis, lock_key, _EXPORT_LOCK_TTL_SECONDS) if allowed else None
    if token is None:
        raise DomainError(
            "An export is already running or was just made. Try again later.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="export_busy",
        )

    async def body() -> AsyncIterator[str]:
        try:
            async for chunk in export_service.iter_export_json(user):
                yield chunk
        finally:
            await release_lock(redis, lock_key, token)

    return StreamingResponse(body(), media_type="application/json")


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(
    body: AccountDeleteRequest | None = None,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings_dep),
    redis: Redis = Depends(get_redis),
) -> None:
    # Deleting is for good: the request must say it means it, not only carry a token
    # (security review, 2026-11-25). The phone's confirm dialog sends it.
    confirmed = require_delete_confirmation(body, "Confirm the deletion to delete the account.")
    apple_code = confirmed.apple_authorization_code
    # Complete, or refused whole with the shared 503 ``unavailable`` (core/unavailable.py)
    # when Redis or the database fails before the rows commit: still signed in, so the
    # phone's retry deletes it (``account.lifecycle.delete_account``).
    await account_lifecycle.delete_account(
        session, redis, settings, user, apple_authorization_code=apple_code
    )
