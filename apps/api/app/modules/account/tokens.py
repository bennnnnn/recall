"""JWT access + refresh lifecycle with Redis rotation and revocation.

Rotated-out refresh tokens are tombstoned (the account, and beside it the
session). Reuse ends the session the token belonged to (its successor and every
access token it issued), the token family of RFC 9700 §4.14.2; the account's
other devices stay signed in. For ``ROTATION_GRACE_SECONDS`` after a rotation,
the same token presented again is that rotation's duplicate (a second refresh
already in flight, or a retry whose answer was lost to an app reload or a
dropped connection), not theft: it is answered with the same successor.
"""

from __future__ import annotations

import json
import logging
import secrets
from datetime import UTC, datetime
from typing import Any, NoReturn
from uuid import UUID, uuid4

import jwt
from redis.asyncio import Redis
from redis.exceptions import RedisError, WatchError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.access_tokens import create_access_token, signed_session_id
from app.core.access_tokens import redis_str as _redis_str
from app.core.access_tokens import revoked_key as _revoked_key
from app.core.access_tokens import revoked_session_key as _revoked_session_key
from app.core.access_tokens import revoked_since_key as _revoked_since_key
from app.core.access_tokens import verify_access_token as verify_access_token
from app.core.config import Settings
from app.exceptions import AuthenticationError, RedisUnavailableError
from app.models.schemas import UserOut
from app.models.schemas.auth import REFRESH_TOKEN_MAX_CHARS
from app.repositories import users as users_repo

logger = logging.getLogger(__name__)

_REFRESH_PREFIX = "refresh:"
_REFRESH_TOMBSTONE_PREFIX = "refresh_used:"
# The session a rotated-out token belonged to, beside its tombstone (which keeps holding the
# account id alone, as the release before this one reads it during a rollout or rollback).
_REFRESH_TOMBSTONE_SESSION_PREFIX = "refresh_used_session:"
_USER_REFRESH_SET_PREFIX = "refresh_user:"

# How long a rotated-out refresh token is remembered as "already used" —
# long enough to catch a delayed reuse attempt (e.g. an attacker replaying a
# stolen token after the legitimate device already rotated it), short enough
# to bound Redis growth. Independent of the refresh token's own TTL.
_REUSE_DETECTION_WINDOW_SECONDS = 24 * 60 * 60
# How long a rotated-out token still gets its successor: an app reload lost a refresh's
# answer and sent the token again 7 s later (2026-11-02), and as reuse it signed every
# device out. The phone gives up on a refresh after 15 s and tries again (`client.ts`),
# so a window of 10 s took its own retry for theft (auth review, 2026-12-21). Whoever
# holds the token in this window gets the successor: keep it about a minute.
ROTATION_GRACE_SECONDS = 60
_REFRESH_GRACE_PREFIX = "refresh_grace:"
_MAX_SESSION_TRANSACTION_ATTEMPTS = 3
# Live sessions one account keeps: a sign-in past it ends the least recently used ones.
# There was no cap, so a loop of sign-ins grew the account's set (and the Security list,
# read whole) without bound. A person with a phone, a tablet and the web uses a handful.
MAX_SESSIONS_PER_ACCOUNT = 20


def _is_refresh_token(token: str | None) -> bool:
    """A string that may be one of our refresh tokens: anything longer never becomes part
    of a Redis key (the cookie path skips the request schema's bound)."""
    return bool(token) and len(token or "") <= REFRESH_TOKEN_MAX_CHARS


def _refresh_key(token: str) -> str:
    return f"{_REFRESH_PREFIX}{token}"


def _tombstone_key(token: str) -> str:
    return f"{_REFRESH_TOMBSTONE_PREFIX}{token}"


def _grace_key(token: str) -> str:
    return f"{_REFRESH_GRACE_PREFIX}{token}"


def _user_refresh_set_key(user_id: UUID) -> str:
    return f"{_USER_REFRESH_SET_PREFIX}{user_id}"


def parse_refresh_record(raw: str | bytes) -> dict[str, Any] | None:
    """The stored session, or None for a record this release never writes.

    Every record has carried ``user_id`` and ``session_id`` since 2026-09-11 and lives
    ``jwt_refresh_expire_days``; anything else is refused, and that device signs in again.
    """
    try:
        data = json.loads(_redis_str(raw))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    session_id = data.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return None
    try:
        UUID(str(data.get("user_id")))
    except ValueError:
        return None
    return data


def _refresh_payload(
    user_id: UUID,
    session_id: str,
    *,
    created_at: str,
    last_seen_at: str,
    device_label: str | None,
    platform: str | None,
) -> str:
    return json.dumps(
        {
            "user_id": str(user_id),
            "session_id": session_id,
            "created_at": created_at,
            "last_seen_at": last_seen_at,
            "device_label": device_label,
            "platform": platform,
        }
    )


def session_id_from_access_token(token: str, settings: Settings) -> str | None:
    return signed_session_id(token, settings)


async def issue_token_pair(
    redis: Redis,
    user_id: UUID,
    settings: Settings,
    *,
    device_label: str | None = None,
    platform: str | None = None,
) -> tuple[str, str]:
    session_id = str(uuid4())
    now = datetime.now(UTC).isoformat()
    access_token = create_access_token(user_id, settings, session_id=session_id)
    refresh_token = secrets.token_urlsafe(32)
    ttl = settings.jwt_refresh_expire_days * 86_400
    user_set_key = _user_refresh_set_key(user_id)
    payload = _refresh_payload(
        user_id,
        session_id,
        created_at=now,
        last_seen_at=now,
        device_label=device_label,
        platform=platform,
    )
    try:
        await _drop_expired_sessions(redis, user_set_key)
        await _end_sessions_past_cap(redis, user_id, settings)
        async with redis.pipeline(transaction=True) as pipe:
            pipe.set(_refresh_key(refresh_token), payload, ex=ttl)
            pipe.sadd(user_set_key, refresh_token)
            pipe.expire(user_set_key, ttl)
            await pipe.execute()
    except RedisError as exc:
        logger.warning("Token issue failed; Redis unavailable", exc_info=True)
        raise RedisUnavailableError() from exc
    return access_token, refresh_token


async def _drop_expired_sessions(redis: Redis, user_set_key: str) -> None:
    """Remove set members whose refresh token has expired on its own.

    Logout, revoke and rotation remove their member; a token that just runs
    out its TTL did not, and each sign-in renews the set's TTL, so the set
    grew for as long as the user kept signing in.
    """
    members = [_redis_str(member) for member in await redis.smembers(user_set_key)]
    if not members:
        return
    async with redis.pipeline(transaction=False) as pipe:
        for token in members:
            pipe.exists(_refresh_key(token))
        live = await pipe.execute()
    expired = [token for token, exists in zip(members, live, strict=True) if not exists]
    if expired:
        await redis.srem(user_set_key, *expired)


async def _end_sessions_past_cap(redis: Redis, user_id: UUID, settings: Settings) -> None:
    """Make room for one more session: the least recently used past the cap end, in one
    round trip. An account from before the cap may hold thousands; ended one at a time,
    each cost a write and a watched transaction inside the sign-in request.

    A refresh of one of them racing this finds its token gone and is refused, as after a
    sign-out (``refresh_token_pair`` watches the key).
    """
    sessions = await list_sessions(redis, user_id, current_session_id=None)
    stale = sessions[MAX_SESSIONS_PER_ACCOUNT - 1 :]
    if not stale:
        return
    revoked_for = max(60, settings.jwt_expire_minutes * 60)
    tokens = [str(item["_refresh_token"]) for item in stale]
    async with redis.pipeline(transaction=True) as pipe:
        for item in stale:
            pipe.set(_revoked_session_key(str(item["id"])), "1", ex=revoked_for)
        pipe.delete(*[_refresh_key(token) for token in tokens])
        pipe.srem(_user_refresh_set_key(user_id), *tokens)
        await pipe.execute()


async def _revoke_all_refresh_tokens(redis: Redis, user_id: UUID, settings: Settings) -> None:
    """Revoke the complete live set atomically, including concurrent rotations."""
    user_set_key = _user_refresh_set_key(user_id)
    async with redis.pipeline(transaction=True) as pipe:
        for _ in range(_MAX_SESSION_TRANSACTION_ATTEMPTS):
            try:
                await pipe.watch(user_set_key)
                live_tokens = await pipe.smembers(user_set_key)
                pipe.multi()
                if live_tokens:
                    pipe.delete(*[_refresh_key(_redis_str(t)) for t in live_tokens])
                pipe.delete(user_set_key)
                pipe.set(
                    _revoked_since_key(user_id),
                    datetime.now(UTC).timestamp(),
                    ex=max(60, settings.jwt_expire_minutes * 60),
                )
                await pipe.execute()
                return
            except WatchError:
                # A new login or rotation changed the live set. Include it in
                # the next snapshot instead of leaving an untracked session.
                continue
    raise RedisUnavailableError()


async def purge_user_sessions(redis: Redis, user_id: UUID, settings: Settings) -> None:
    """Revoke every refresh token + outstanding access token for a user.

    Used on account deletion — without this, a logged-in client keeps a
    working access token after `DELETE /auth/me` and can still hit endpoints
    until the token's own exp (the DB user check is the only remaining gate).

    M1: Redis failures are NOT swallowed — if we can't purge sessions, the
    delete fails (503) so the client knows to retry. Silently succeeding
    leaves live sessions that can call the API until JWT expiry.
    """
    try:
        await _revoke_all_refresh_tokens(redis, user_id, settings)
    except RedisError as exc:
        logger.warning("Session purge failed; Redis unavailable", exc_info=True)
        raise RedisUnavailableError() from exc


def _tombstone_session_key(token: str) -> str:
    return f"{_REFRESH_TOMBSTONE_SESSION_PREFIX}{token}"


async def _end_token_family(
    redis: Redis, user_id: UUID, session_id: str, settings: Settings, *, held_only: bool = False
) -> bool:
    """End one session whole and atomically: every live refresh token of the account whose
    record names ``session_id``, a rotation landing meanwhile included (it changes the
    watched set, and the end is read again), and every access token the session issued.
    Whether the session had a live token. ``held_only``: a session the account holds no
    live token of is left alone, nothing written (an id named by a caller, not a token)."""
    try:
        return await _end_token_family_once(redis, user_id, session_id, settings, held_only)
    except RedisError as exc:
        logger.warning("Session end failed; Redis unavailable", exc_info=True)
        raise RedisUnavailableError() from exc


async def session_is_live(redis: Redis, user_id: UUID, session_id: str) -> bool:
    """Check the refresh family in a consistent snapshot, retrying across rotation."""
    key = _user_refresh_set_key(user_id)
    try:
        async with redis.pipeline(transaction=True) as pipe:
            for _ in range(_MAX_SESSION_TRANSACTION_ATTEMPTS):
                try:
                    await pipe.watch(key)
                    members = await pipe.smembers(key)
                    if not members:
                        return False
                    pipe.multi()
                    pipe.mget([_refresh_key(_redis_str(token)) for token in members])
                    (records,) = await pipe.execute()
                    return any(
                        raw is not None
                        and (record := parse_refresh_record(raw)) is not None
                        and str(record["session_id"]) == session_id
                        for raw in records
                    )
                except WatchError:
                    continue
    except RedisError as exc:
        raise RedisUnavailableError() from exc
    raise RedisUnavailableError()


async def _end_token_family_once(
    redis: Redis, user_id: UUID, session_id: str, settings: Settings, held_only: bool
) -> bool:
    user_set_key = _user_refresh_set_key(user_id)
    async with redis.pipeline(transaction=True) as pipe:
        for _ in range(_MAX_SESSION_TRANSACTION_ATTEMPTS):
            try:
                await pipe.watch(user_set_key)
                members = [_redis_str(token) for token in await pipe.smembers(user_set_key)]
                keys = [_refresh_key(token) for token in members]
                raws = await pipe.mget(*keys) if keys else []
                family = [
                    token
                    for token, raw in zip(members, raws, strict=True)
                    if raw is not None
                    and (record := parse_refresh_record(raw)) is not None
                    and str(record["session_id"]) == session_id
                ]
                pipe.multi()
                if held_only and not family:
                    # Nothing held, unless the set changed meanwhile (a rotation can delete
                    # the record read, its successor unseen): the watched EXEC says which.
                    pipe.exists(user_set_key)
                    await pipe.execute()
                    return False
                if family:
                    pipe.delete(*[_refresh_key(token) for token in family])
                    pipe.srem(user_set_key, *family)
                pipe.set(
                    _revoked_session_key(session_id),
                    "1",
                    ex=max(60, settings.jwt_expire_minutes * 60),
                )
                await pipe.execute()
                return bool(family)
            except WatchError:
                continue
    raise RedisUnavailableError()


async def _reject_invalid_refresh(redis: Redis, refresh_token: str, settings: Settings) -> NoReturn:
    tombstoned = await redis.get(_tombstone_key(refresh_token))
    if tombstoned is not None:
        user_id = UUID(_redis_str(tombstoned))
        session_raw = await redis.get(_tombstone_session_key(refresh_token))
        if session_raw is None:
            # Rotated before sessions were named beside tombstones: the whole account.
            logger.warning("Refresh token reuse for user_id=%s: revoking all sessions", user_id)
            await _revoke_all_refresh_tokens(redis, user_id, settings)
        else:
            # The token's own family: whoever replays it, and the device it was rotated on,
            # lose this session; the account's other devices are untouched.
            logger.warning("Refresh token reuse for user_id=%s: ending its session", user_id)
            await _end_token_family(redis, user_id, _redis_str(session_raw), settings)
    raise AuthenticationError("Invalid refresh token")


async def _answer_again_or_reject(
    redis: Redis,
    refresh_token: str,
    session: AsyncSession,
    settings: Settings,
    read_user: UserOut | None = None,
) -> tuple[str, str, UserOut]:
    """A token rotated within the grace gets its successor again; another dead one is refused.

    Within the grace it is a duplicate, never theft: once its successor ended (signed out,
    purged, rotated on) it is refused without revoking the account's other sessions."""
    successor_raw = await redis.get(_grace_key(refresh_token))
    if successor_raw is None:
        await _reject_invalid_refresh(redis, refresh_token, settings)
    successor = _redis_str(successor_raw)
    raw = await redis.get(_refresh_key(successor))
    record = parse_refresh_record(raw) if raw is not None else None
    if record is None:
        raise AuthenticationError("Invalid refresh token")
    user_id = UUID(str(record["user_id"]))
    user_out = read_user if read_user is not None and read_user.id == user_id else None
    if user_out is None:
        user = await users_repo.get_by_id(session, user_id)
        if user is None:
            raise AuthenticationError("User not found")
        user_out = UserOut.model_validate(user)
    # Issued before the last liveness read: a purge after that read revokes it (iat <= cutoff).
    access_token = create_access_token(user_id, settings, session_id=str(record["session_id"]))
    if await redis.get(_refresh_key(successor)) != raw:
        raise AuthenticationError("Invalid refresh token")
    return access_token, successor, user_out


async def refresh_token_pair(
    redis: Redis,
    refresh_token: str,
    session: AsyncSession,
    settings: Settings,
    *,
    device_label: str | None = None,
    platform: str | None = None,
) -> tuple[str, str, UserOut]:
    if not _is_refresh_token(refresh_token):
        raise AuthenticationError("Invalid refresh token")
    try:
        key = _refresh_key(refresh_token)
        user_id_raw = await redis.get(key)
        if user_id_raw is None:
            return await _answer_again_or_reject(redis, refresh_token, session, settings)
        record = parse_refresh_record(user_id_raw)
        if record is None:
            await revoke_refresh_token(redis, refresh_token)
            raise AuthenticationError("Invalid refresh token")
        user_id = UUID(str(record["user_id"]))

        # Finish fallible DB reads / response validation before consuming the
        # credential. A transient failure must leave it available for retry.
        user = await users_repo.get_by_id(session, user_id)
        if user is None:
            await revoke_refresh_token(redis, refresh_token)
            raise AuthenticationError("User not found")
        user_out = UserOut.model_validate(user)
        session_id = str(record["session_id"])
        created_raw = record.get("created_at")
        created_at = created_raw if isinstance(created_raw, str) else datetime.now(UTC).isoformat()
        now = datetime.now(UTC).isoformat()
        existing_label = (
            record.get("device_label") if isinstance(record.get("device_label"), str) else None
        )
        existing_platform = (
            record.get("platform") if isinstance(record.get("platform"), str) else None
        )
        access_token = create_access_token(user_id, settings, session_id=session_id)
        new_refresh = secrets.token_urlsafe(32)
        ttl = settings.jwt_refresh_expire_days * 86_400
        user_set_key = _user_refresh_set_key(user_id)
        payload = _refresh_payload(
            user_id,
            session_id,
            created_at=created_at,
            last_seen_at=now,
            device_label=device_label or existing_label,
            platform=platform or existing_platform,
        )
        async with redis.pipeline(transaction=True) as pipe:
            try:
                await pipe.watch(key)
                if await pipe.get(key) != user_id_raw:
                    await pipe.reset()
                    return await _answer_again_or_reject(
                        redis, refresh_token, session, settings, user_out
                    )
                pipe.multi()
                pipe.delete(key)
                pipe.set(
                    _tombstone_key(refresh_token),
                    str(user_id),
                    ex=_REUSE_DETECTION_WINDOW_SECONDS,
                )
                pipe.set(
                    _tombstone_session_key(refresh_token),
                    session_id,
                    ex=_REUSE_DETECTION_WINDOW_SECONDS,
                )
                pipe.set(_grace_key(refresh_token), new_refresh, ex=ROTATION_GRACE_SECONDS)
                pipe.srem(user_set_key, refresh_token)
                pipe.set(_refresh_key(new_refresh), payload, ex=ttl)
                pipe.sadd(user_set_key, new_refresh)
                pipe.expire(user_set_key, ttl)
                await pipe.execute()
            except WatchError as exc:
                if await redis.get(key) == user_id_raw:
                    # Redis also reports lost WATCH connections as WatchError.
                    # The credential is still live: let the client retry it.
                    raise RedisUnavailableError() from exc
                # Logout/purge or another refresh won. Never recreate a session that
                # disappeared meanwhile; a refresh that won left its successor for this one.
                return await _answer_again_or_reject(
                    redis, refresh_token, session, settings, user_out
                )
    except RedisError as exc:
        logger.warning("Refresh token Redis op failed; Redis unavailable", exc_info=True)
        raise RedisUnavailableError() from exc
    return access_token, new_refresh, user_out


async def _live_refresh_record(redis: Redis, refresh_token: str) -> dict[str, Any] | None:
    """A live refresh token's session record, read without using the token up."""
    if not _is_refresh_token(refresh_token):
        return None
    try:
        raw = await redis.get(_refresh_key(refresh_token))
    except RedisError as exc:
        raise RedisUnavailableError() from exc
    return parse_refresh_record(raw) if raw is not None else None


async def refresh_token_user(redis: Redis, refresh_token: str) -> UUID | None:
    """The account a live refresh token belongs to, read without using the token up."""
    record = await _live_refresh_record(redis, refresh_token)
    return UUID(str(record["user_id"])) if record is not None else None


async def refresh_token_session(redis: Redis, refresh_token: str) -> tuple[UUID, str] | None:
    """Identify a logout credential, including a rotation whose response was lost.

    A rotation record identifies only the original family and never authorizes a sign-in.
    """
    if not _is_refresh_token(refresh_token):
        return None
    record = await _live_refresh_record(redis, refresh_token)
    if record:
        return UUID(str(record["user_id"])), str(record["session_id"])
    try:
        owner, sid = await redis.mget(
            _tombstone_key(refresh_token), _tombstone_session_key(refresh_token)
        )
    except RedisError as exc:
        raise RedisUnavailableError() from exc
    if not owner or not sid:
        return None
    return UUID(_redis_str(owner)), _redis_str(sid)


async def revoke_access_token(redis: Redis, access_token: str, settings: Settings) -> None:
    try:
        payload = jwt.decode(access_token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return
    jti = payload.get("jti")
    exp = payload.get("exp")
    if not jti or not exp:
        return
    ttl = max(1, int(exp - datetime.now(UTC).timestamp()))
    try:
        await redis.set(_revoked_key(str(jti)), "1", ex=ttl)
    except RedisError as exc:
        logger.warning("Access token revoke failed; Redis unavailable", exc_info=True)
        raise RedisUnavailableError() from exc


async def revoke_refresh_token(redis: Redis, refresh_token: str | None) -> None:
    if refresh_token is None or not _is_refresh_token(refresh_token):
        return
    try:
        async with redis.pipeline(transaction=True) as pipe:
            for _ in range(_MAX_SESSION_TRANSACTION_ATTEMPTS):
                try:
                    key = _refresh_key(refresh_token)
                    await pipe.watch(key)
                    user_id_raw = await pipe.get(key)
                    pipe.multi()
                    pipe.delete(key)
                    record = parse_refresh_record(user_id_raw) if user_id_raw is not None else None
                    if record is not None:
                        user_id = UUID(str(record["user_id"]))
                        pipe.srem(_user_refresh_set_key(user_id), refresh_token)
                    await pipe.execute()
                    return
                except WatchError:
                    continue
        raise RedisUnavailableError()
    except RedisError as exc:
        logger.warning("Refresh token revoke failed; Redis unavailable", exc_info=True)
        raise RedisUnavailableError() from exc


class SessionNotFoundError(AuthenticationError):
    """The requested refresh session is not in the live set."""


class CurrentSessionError(AuthenticationError):
    """Caller tried to revoke the session they are currently using."""


async def list_sessions(
    redis: Redis,
    user_id: UUID,
    *,
    current_session_id: str | None,
) -> list[dict[str, Any]]:
    user_set_key = _user_refresh_set_key(user_id)
    try:
        tokens = await redis.smembers(user_set_key)
    except RedisError as exc:
        logger.warning("Session list failed; Redis unavailable", exc_info=True)
        raise RedisUnavailableError() from exc
    refresh_tokens = [_redis_str(raw_token) for raw_token in tokens]
    # One MGET for every session, not a GET each.
    records = (
        await redis.mget([_refresh_key(token) for token in refresh_tokens])
        if refresh_tokens
        else []
    )
    sessions: list[dict[str, Any]] = []
    for refresh_token, raw in zip(refresh_tokens, records, strict=True):
        record = parse_refresh_record(raw) if raw is not None else None
        if record is None:
            continue
        session_id = str(record["session_id"])
        sessions.append(
            {
                "id": session_id,
                "device_label": record.get("device_label")
                if isinstance(record.get("device_label"), str)
                else None,
                "platform": record.get("platform")
                if isinstance(record.get("platform"), str)
                else None,
                "created_at": record.get("created_at")
                if isinstance(record.get("created_at"), str)
                else None,
                "last_seen_at": record.get("last_seen_at")
                if isinstance(record.get("last_seen_at"), str)
                else None,
                "current": bool(current_session_id) and session_id == current_session_id,
                "_refresh_token": refresh_token,
            }
        )
    sessions.sort(key=lambda item: item.get("last_seen_at") or "", reverse=True)
    return sessions


async def revoke_session(
    redis: Redis,
    user_id: UUID,
    session_id: str,
    *,
    current_session_id: str | None,
    settings: Settings,
) -> None:
    """Sign one other device out: its refresh token and its live access token.

    Deleting only the refresh token left that device signed in until its
    access token expired (up to ``jwt_expire_minutes``). Access tokens carry
    the session id (``sid``), so the session is revoked by id for as long as
    any of its access tokens can still be valid.
    """
    if current_session_id and session_id == current_session_id:
        raise CurrentSessionError("Cannot revoke the current session")
    if not await end_session(redis, user_id, session_id, settings=settings):
        raise SessionNotFoundError("Session not found")


async def end_session(redis: Redis, user_id: UUID, session_id: str, *, settings: Settings) -> bool:
    """End one of the account's sessions: its access tokens by id, and its refresh token.
    Whether it was live.

    The session must be one this account holds before anything is written: an id it does
    not hold (another account's, or made up) is refused with nothing revoked. It used to
    write the revocation first, so any caller could end another account's session by id.
    Ended atomically, as reuse ends one: a refresh landing meanwhile is ended too (it was
    read from a snapshot, and the rotated token outlived the end; review of #3196).
    """
    return await _end_token_family(redis, user_id, session_id, settings, held_only=True)


async def end_own_session(
    redis: Redis,
    settings: Settings,
    *,
    access_token: str | None,
    refresh_token: str | None,
) -> None:
    """Sign this device out: the session its own tokens name ends, with every access token
    it issued, and the presented tokens are revoked.

    Revoking only the presented access token's ``jti`` left the session's other access
    tokens (one issued before the last refresh) working until they expired. Each id comes
    from a credential the caller holds: a live refresh token's record, or an access token
    this server signed.
    """
    session_ids: set[str] = set()
    if refresh_token:
        owner = await refresh_token_session(redis, refresh_token)
        if owner is not None:
            user_id, family = owner
            await end_session(redis, user_id, family, settings=settings)
            session_ids.add(family)
    if access_token:
        sid = session_id_from_access_token(access_token, settings)
        if sid:
            session_ids.add(sid)
    for session_id in sorted(session_ids):
        await _revoke_session_id(redis, session_id, settings)
    if access_token:
        await revoke_access_token(redis, access_token, settings)
    await revoke_refresh_token(redis, refresh_token)


async def _revoke_session_id(redis: Redis, session_id: str, settings: Settings) -> None:
    """Refuse every access token of this session for as long as one can still be valid.
    Only for a session the caller has shown is its own."""
    try:
        await redis.set(
            _revoked_session_key(session_id),
            "1",
            ex=max(60, settings.jwt_expire_minutes * 60),
        )
    except RedisError as exc:
        logger.warning("Session revoke failed; Redis unavailable", exc_info=True)
        raise RedisUnavailableError() from exc
