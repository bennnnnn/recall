"""Signing out stops this account's reminders reaching the device.

Logout revoked tokens only; the device's push row stayed, so the scheduler kept putting the
signed-out account's reminder text on the lock screen. ``/auth/logout`` now forgets the
device's push token, and signing out everywhere forgets every device's.
"""

from __future__ import annotations

from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.access_tokens import signed_session_id
from app.core.config import Settings
from app.models.orm import PushToken, User
from app.modules.account import lifecycle
from app.modules.account import tokens as tokens_service
from app.repositories import push_tokens, users

_SETTINGS = Settings(jwt_secret="x" * 32)


async def _user(session) -> User:
    return await users.create(
        session,
        email=f"{uuid4()}@example.com",
        name="Signed in",
        avatar_url=None,
        google_sub=str(uuid4()),
    )


async def _register(
    session, user: User, device: str, *, token: str | None = None, by: str | None = None
) -> str:
    """``by``: the session that registered it (None: a row from before sessions were kept)."""
    token = token or f"ExponentPushToken[{uuid4().hex}]"
    await push_tokens.upsert(
        session,
        user_id=user.id,
        expo_push_token=token,
        platform="ios",
        device_id=device,
        session_id=by,
    )
    return token


async def _tokens(session, user: User) -> set[str]:
    rows = await session.execute(
        select(PushToken.expo_push_token).where(PushToken.user_id == user.id)
    )
    return set(rows.scalars())


async def test_logout_forgets_this_devices_push_token(db_session, fake_redis) -> None:
    user = await _user(db_session)
    phone = await _register(db_session, user, "phone")
    tablet = await _register(db_session, user, "tablet")
    access, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)

    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token=access,
        refresh_token=refresh,
        expo_push_token=phone,
    )

    assert await _tokens(db_session, user) == {tablet}


async def test_an_expired_access_token_still_forgets_it_through_the_refresh_token(
    db_session, fake_redis
) -> None:
    user = await _user(db_session)
    phone = await _register(db_session, user, "phone")
    _access, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)

    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token="expired-or-garbled",
        refresh_token=refresh,
        expo_push_token=phone,
    )

    assert await _tokens(db_session, user) == set()


async def test_a_token_string_alone_never_silences_another_accounts_device(
    db_session, fake_redis
) -> None:
    owner, stranger = await _user(db_session), await _user(db_session)
    owners_phone = await _register(db_session, owner, "phone")
    access, refresh = await tokens_service.issue_token_pair(fake_redis, stranger.id, _SETTINGS)

    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token=access,
        refresh_token=refresh,
        expo_push_token=owners_phone,
    )

    assert await _tokens(db_session, owner) == {owners_phone}


@pytest.mark.parametrize("access_expired", [False, True])
async def test_logout_forgets_the_registration_its_own_session_made(
    db_session, fake_redis, access_expired: bool
) -> None:
    user = await _user(db_session)
    access, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    phone = await _register(db_session, user, "phone", by=signed_session_id(access, _SETTINGS))

    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token="expired-or-garbled" if access_expired else access,
        refresh_token=refresh,
        expo_push_token=phone,
    )

    assert await _tokens(db_session, user) == set()


@pytest.mark.parametrize("access_expired", [False, True])
async def test_a_late_logout_leaves_a_later_sign_ins_registration_be(
    db_session, fake_redis, access_expired: bool
) -> None:
    """#3149 review: a logout owed by the phone (offline at sign-out) reached the server
    after the same account signed in again and registered the phone anew; it deleted that
    registration by account and token string, and the new session got no reminders."""
    user = await _user(db_session)
    old_access, old_refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    phone = await _register(db_session, user, "phone", by=signed_session_id(old_access, _SETTINGS))
    new_access, _ = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    await _register(
        db_session, user, "phone", token=phone, by=signed_session_id(new_access, _SETTINGS)
    )

    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token="expired-or-garbled" if access_expired else old_access,
        refresh_token=old_refresh,
        expo_push_token=phone,
    )

    assert await _tokens(db_session, user) == {phone}


async def test_signing_out_everywhere_forgets_every_device(db_session, fake_redis) -> None:
    user, other = await _user(db_session), await _user(db_session)
    await _register(db_session, user, "phone")
    await _register(db_session, user, "tablet")
    others = await _register(db_session, other, "phone")
    access, _refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)

    await lifecycle.logout_everywhere(
        db_session, fake_redis, _SETTINGS, user.id, access_token=access
    )

    assert await _tokens(db_session, user) == set()
    assert await _tokens(db_session, other) == {others}


@pytest.mark.parametrize("with_push_token", [False, True])
async def test_logout_without_a_session_proof_keeps_every_row(
    db_session, fake_redis, with_push_token: bool
) -> None:
    user = await _user(db_session)
    phone = await _register(db_session, user, "phone")

    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token=None,
        refresh_token="never-issued",
        expo_push_token=phone if with_push_token else None,
    )

    assert await _tokens(db_session, user) == {phone}


async def test_lost_rotation_reply_still_unregisters_and_ends_the_family(db_session, fake_redis):
    user = await _user(db_session)
    access, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    phone = await _register(db_session, user, "phone", by=signed_session_id(access, _SETTINGS))
    _, successor, _ = await tokens_service.refresh_token_pair(
        fake_redis, refresh, db_session, _SETTINGS
    )
    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token="expired",
        refresh_token=refresh,
        expo_push_token=phone,
    )
    assert await _tokens(db_session, user) == set()
    assert await tokens_service.refresh_token_user(fake_redis, successor) is None


async def test_logout_cleans_a_revoked_registration_on_the_same_phone(db_session, fake_redis):
    user = await _user(db_session)
    old, _ = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    sid = signed_session_id(old, _SETTINGS)
    assert sid
    phone = await _register(db_session, user, "phone", by=sid)
    await tokens_service.end_session(fake_redis, user.id, sid, settings=_SETTINGS)
    await fake_redis.delete(f"revoked:sid:{sid}")
    access, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token=access,
        refresh_token=refresh,
        expo_push_token=phone,
    )
    assert await _tokens(db_session, user) == set()


@pytest.mark.parametrize("access_only", [False, True])
async def test_logout_retries_push_cleanup_after_revocation(
    db_session, fake_redis, access_only: bool
):
    user = await _user(db_session)
    access, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    phone = await _register(db_session, user, "phone", by=signed_session_id(access, _SETTINGS))

    async def logout():
        await lifecycle.logout(
            db_session,
            fake_redis,
            _SETTINGS,
            access_token=access,
            refresh_token=None if access_only else refresh,
            expo_push_token=phone,
        )

    with (
        patch.object(push_tokens, "delete_token", side_effect=OSError("database")),
        pytest.raises(OSError),
    ):
        await logout()
    await db_session.rollback()
    await logout()
    await db_session.refresh(user)
    assert await _tokens(db_session, user) == set()
    assert not await fake_redis.keys("logout:push:*")


async def test_remote_revoke_removes_only_that_sessions_phone(db_session, fake_redis):
    user = await _user(db_session)
    phone, _ = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    tablet, _ = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    sid = signed_session_id(phone, _SETTINGS)
    other = signed_session_id(tablet, _SETTINGS)
    assert sid and other
    await _register(db_session, user, "phone", by=sid)
    kept = await _register(db_session, user, "tablet", by=other)
    await lifecycle.revoke_device(
        db_session, fake_redis, user.id, sid, current_session_id=other, settings=_SETTINGS
    )
    assert await _tokens(db_session, user) == {kept}


@pytest.mark.parametrize("remembered", [True, False])
async def test_logout_cleans_a_rotation_whose_response_was_lost(db_session, fake_redis, remembered):
    user = await _user(db_session)
    access, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    sid = signed_session_id(access, _SETTINGS)
    old = await _register(db_session, user, "phone", by=sid)
    new = await _register(db_session, user, "phone", by=sid)
    assert await _tokens(db_session, user) == {new}
    await lifecycle.logout(
        db_session,
        fake_redis,
        _SETTINGS,
        access_token=access,
        refresh_token=refresh,
        expo_push_token=old if remembered else None,
    )
    assert not await _tokens(db_session, user)


async def test_newer_owner_rotating_during_logout_is_rechecked(db_session, fake_redis):
    user = await _user(db_session)
    old, old_refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    new, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    phone = await _register(db_session, user, "phone", by=signed_session_id(new, _SETTINGS))
    pipeline = type(fake_redis.pipeline())
    original = pipeline.smembers
    checks = 0

    async def rotate_after_read(pipe, key):
        nonlocal checks
        members = await original(pipe, key)
        if key == tokens_service._user_refresh_set_key(user.id):
            checks += 1
            if checks == 1:
                await tokens_service.refresh_token_pair(fake_redis, refresh, db_session, _SETTINGS)
        return members

    live = tokens_service.session_is_live

    async def checking(*args):
        with patch.object(pipeline, "smembers", rotate_after_read):
            return await live(*args)

    with patch.object(tokens_service, "session_is_live", checking):
        await lifecycle.logout(
            db_session,
            fake_redis,
            _SETTINGS,
            access_token=old,
            refresh_token=old_refresh,
            expo_push_token=phone,
        )
    assert checks >= 2
    assert await _tokens(db_session, user) == {phone}


async def test_remote_revoke_retries_a_failed_commit_without_a_live_family(db_session, fake_redis):
    user = await _user(db_session)
    uid = user.id
    access, _ = await tokens_service.issue_token_pair(fake_redis, uid, _SETTINGS)
    sid = signed_session_id(access, _SETTINGS)
    assert sid
    await _register(db_session, user, "phone", by=sid)

    async def revoke():
        await lifecycle.revoke_device(
            db_session, fake_redis, uid, sid, current_session_id="other", settings=_SETTINGS
        )

    with (
        patch.object(db_session, "commit", side_effect=OSError("database")),
        pytest.raises(OSError),
    ):
        await revoke()
    await db_session.rollback()
    assert not await tokens_service.session_is_live(fake_redis, uid, sid)
    await revoke()
    await db_session.refresh(user)
    assert not await _tokens(db_session, user)
    with pytest.raises(tokens_service.SessionNotFoundError):
        await revoke()


async def test_logout_everywhere_takes_the_registration_lock_before_revocation(
    db_session, fake_redis
):
    user = await _user(db_session)
    locked = False

    async def lock(session, uid):
        nonlocal locked
        assert session is db_session and uid == user.id
        locked = True

    async def purge(*args):
        assert locked

    with (
        patch.object(users, "lock_for_delete", lock),
        patch.object(tokens_service, "purge_user_sessions", purge),
    ):
        await lifecycle.logout_everywhere(
            db_session, fake_redis, _SETTINGS, user.id, access_token=None
        )


async def test_logout_retry_learns_the_push_token_after_a_failed_commit(db_session, fake_redis):
    user = await _user(db_session)
    access, refresh = await tokens_service.issue_token_pair(fake_redis, user.id, _SETTINGS)
    phone = await _register(db_session, user, "phone", by=signed_session_id(access, _SETTINGS))

    async def logout(token):
        await lifecycle.logout(
            db_session,
            fake_redis,
            _SETTINGS,
            access_token=access,
            refresh_token=refresh,
            expo_push_token=token,
        )

    with (
        patch.object(db_session, "commit", side_effect=OSError("database")),
        pytest.raises(OSError),
    ):
        await logout(None)
    await db_session.rollback()
    await logout(phone)
    await db_session.refresh(user)
    assert await _tokens(db_session, user) == set()
    assert not await fake_redis.keys("logout:push:*")


async def test_failed_global_cleanup_keeps_auth_for_retry(db_session, fake_redis):
    user = await _user(db_session)
    uid = user.id
    access, _ = await tokens_service.issue_token_pair(fake_redis, uid, _SETTINGS)
    await _register(db_session, user, "phone")

    async def logout():
        await lifecycle.logout_everywhere(
            db_session, fake_redis, _SETTINGS, uid, access_token=access
        )

    with (
        patch.object(db_session, "commit", side_effect=OSError("database")),
        pytest.raises(OSError),
    ):
        await logout()
    await db_session.rollback()
    assert await tokens_service.verify_access_token(fake_redis, access, _SETTINGS) == uid
    await db_session.refresh(user)
    delete = push_tokens.delete_for_user
    writes = 0
    locked = False
    lock = users.lock_for_delete
    listing = push_tokens.list_for_user

    async def acquire(*args):
        nonlocal locked
        await lock(*args)
        locked = True

    async def inspect(*args):
        assert locked, "every check must hold the registration lock"
        return await listing(*args)

    async def concurrent_registration(*args):
        nonlocal writes, locked
        await delete(*args)
        locked = False
        writes += 1
        if writes == 1:
            await _register(db_session, user, "tablet")

    with (
        patch.object(push_tokens, "delete_for_user", concurrent_registration),
        patch.object(users, "lock_for_delete", acquire),
        patch.object(push_tokens, "list_for_user", inspect),
    ):
        await logout()
    assert writes == 2
    assert await _tokens(db_session, user) == set()
