"""Registering and removing a phone's push token over HTTP."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.access_tokens import create_access_token
from app.core.config import Settings
from app.core.db import get_db
from app.exceptions import AuthenticationError
from app.modules.notifications import api as push_api
from app.tests.api_support import api_user, app_with_user

_TOKEN = "ExponentPushToken[abc123_DEF-456]"


async def _call(
    method: str,
    body: dict[str, object],
    *,
    session_id: str | None = "session-1",
    revoked: bool = False,
) -> tuple[int, AsyncMock, AsyncMock]:
    user = api_user()
    # Signed as the app's settings sign (app_with_user's), naming the caller's session.
    bearer = create_access_token(user.id, Settings(), session_id=session_id)
    app = app_with_user(user)
    app.dependency_overrides[get_db] = lambda: AsyncMock()
    app.dependency_overrides[push_api.get_redis] = lambda: MagicMock()
    upsert, delete = AsyncMock(), AsyncMock()
    acquired = False

    async def lock(*args):
        nonlocal acquired
        acquired = True

    async def verify(*args):
        assert acquired, "The earlier authentication can go stale while waiting on the lock"
        if revoked:
            raise AuthenticationError("Ended")
        return user.id

    with (
        patch.object(push_api.users_repo, "lock_for_delete", lock),
        patch.object(push_api, "verify_access_token", verify),
        patch.object(push_api.push_repo, "upsert", upsert),
        patch.object(push_api.push_repo, "delete_token", delete),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            response = await c.request(
                method,
                "/users/push-token",
                json=body,
                headers={"Authorization": f"Bearer {bearer}"},
            )
    return response.status_code, upsert, delete


@pytest.mark.asyncio
async def test_turning_push_off_removes_the_token_with_only_the_token() -> None:
    # What the phone sends: no platform. It used to get a 422 and the token stayed.
    status, _, delete = await _call("DELETE", {"expo_push_token": _TOKEN})
    assert status == 204
    assert delete.await_args is not None and delete.await_args.args[2] == _TOKEN


@pytest.mark.asyncio
@pytest.mark.parametrize("token", [_TOKEN, "ExpoPushToken[xyz]"])
async def test_a_real_push_token_registers(token: str) -> None:
    status, upsert, _ = await _call("POST", {"expo_push_token": token, "platform": "ios"})
    assert status == 204 and upsert.await_args is not None
    assert upsert.await_args.kwargs["expo_push_token"] == token


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "token", ["not-a-token", "ExponentPushToken[]", "ExponentPushToken[a b]", "Token[abc]x"]
)
async def test_something_that_is_not_a_push_token_is_refused(token: str) -> None:
    status, upsert, _ = await _call("POST", {"expo_push_token": token, "platform": "ios"})
    assert status == 422
    upsert.assert_not_awaited()
    status, _, delete = await _call("DELETE", {"expo_push_token": token})
    assert status == 422
    delete.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id", ["session-1", None])
async def test_a_registration_names_the_session_that_made_it(session_id: str | None) -> None:
    """An owed logout of an earlier session must leave a later sign-in's registration be
    (account/lifecycle.py): the row records which session registered it."""
    status, upsert, _ = await _call(
        "POST", {"expo_push_token": _TOKEN, "platform": "ios"}, session_id=session_id
    )
    assert status == 204 and upsert.await_args is not None
    assert upsert.await_args.kwargs["session_id"] == session_id


@pytest.mark.asyncio
async def test_registration_rechecks_session_before_upserting() -> None:
    status, upsert, _ = await _call(
        "POST", {"expo_push_token": _TOKEN, "platform": "ios"}, revoked=True
    )
    assert status == 401
    upsert.assert_not_awaited()


@pytest.mark.asyncio
async def test_unregister_rechecks_and_matches_the_calling_session() -> None:
    status, _, delete = await _call("DELETE", {"expo_push_token": _TOKEN}, session_id="S1")
    assert status == 204 and delete.await_args is not None
    assert delete.await_args.kwargs["registered_by"] == "S1"
    status, _, delete = await _call("DELETE", {"expo_push_token": _TOKEN}, revoked=True)
    assert status == 401
    delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_new_account_registers_after_a_stalled_writer_for_this_install(db_session):
    import asyncio

    from app.core.db import SessionLocal

    first, second = api_user(), api_user()
    first_writing, release, second_started = asyncio.Event(), asyncio.Event(), asyncio.Event()
    written = []
    body = push_api.PushTokenIn(expo_push_token=_TOKEN, platform="ios", device_id="shared-phone")

    async def write(session, *, user_id, **kwargs):
        if session is old:
            first_writing.set()
            await release.wait()
        written.append(user_id)
        await session.commit()

    async def register(session, user):
        credentials = push_api.HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=create_access_token(user.id, Settings(), session_id="session"),
        )
        if session is new:
            second_started.set()
        await push_api.register_push_token(
            body, user, session, Settings(), credentials, MagicMock()
        )

    async with SessionLocal() as old, SessionLocal() as new, asyncio.timeout(5):
        with (
            patch.object(push_api, "verify_access_token", AsyncMock()),
            patch.object(push_api.users_repo, "lock_for_delete", AsyncMock()),
            patch.object(push_api.push_repo, "upsert", side_effect=write),
        ):
            previous = asyncio.create_task(register(old, first))
            await first_writing.wait()
            following = asyncio.create_task(register(new, second))
            await second_started.wait()
            try:
                done, _ = await asyncio.wait([following], timeout=0.1)
                assert not done
                assert not written
            finally:
                release.set()
                await asyncio.gather(previous, following)
            assert written == [first.id, second.id]
