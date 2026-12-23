"""A forced update: a build older than ``MIN_APP_VERSION`` is refused, every other call served.

Nothing could stop a build with a bad bug, or one this API no longer speaks to, once it was
on phones: the server read the build's version only for its logs. Now a version below the
minimum gets 426 ``update_required`` with both stores' addresses, and the phone shows only
"Update Raylem". Off by default, and a call naming no version is always served.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from app.core.app_release import release_numbers
from app.core.app_version_gate import (
    UPDATE_REQUIRED_CLOSE_CODE,
    AppVersionGateMiddleware,
    update_required_detail,
)
from app.core.client_version import APP_VERSION_HEADER
from app.core.config import Settings, validate_production_settings
from app.tests.production_settings import production_settings

_APP_STORE = "https://apps.apple.com/app/raylem/id123"
_PLAY_STORE = "https://play.google.com/store/apps/details?id=com.raylem.app"


async def _served(_request: Request) -> JSONResponse:
    return JSONResponse({"served": True})


async def _socket(websocket: WebSocket) -> None:
    await websocket.accept()
    await websocket.send_json({"served": True})
    await websocket.close()


def _client(minimum: str) -> TestClient:
    app = Starlette(
        routes=[
            Route("/chats", _served),
            Route("/health/dependencies", _served),
            Route("/auth/logout", _served, methods=["POST"]),
            WebSocketRoute("/ws/chat", _socket),
        ]
    )
    app.add_middleware(
        AppVersionGateMiddleware,
        minimum=minimum,
        app_store_url=_APP_STORE,
        play_store_url=_PLAY_STORE,
    )
    return TestClient(app)


@pytest.mark.parametrize(
    ("version", "release"),
    [
        ("1.4.0", (1, 4, 0)),
        ("1.4", (1, 4, 0)),
        ("2", (2, 0, 0)),
        ("1.4.0+42", (1, 4, 0)),
        ("1.10.2-beta.1+7", (1, 10, 2)),
        ("1.4.0.1", None),
        ("v1.4.0", None),
        ("dev", None),
        ("", None),
    ],
)
def test_release_numbers_read_the_release_at_the_front(
    version: str, release: tuple[int, int, int] | None
) -> None:
    assert release_numbers(version) == release


@pytest.mark.parametrize(
    ("version", "status"),
    [
        ("1.3.9+40", 426),
        ("1.3", 426),
        ("0.9.0", 426),
        ("1.4.0+41", 200),
        ("1.4", 200),
        ("1.10.0", 200),
        ("2.0.0", 200),
        # A version this cannot read is served: no negotiation on what it cannot tell.
        ("dev-build", 200),
    ],
)
def test_a_version_below_the_minimum_is_refused(version: str, status: int) -> None:
    response = _client("1.4.0").get("/chats", headers={APP_VERSION_HEADER: version})
    assert response.status_code == status
    if status == 426:
        assert response.json() == {"detail": update_required_detail(_APP_STORE, _PLAY_STORE)}
        assert response.json()["detail"]["code"] == "update_required"
        assert response.headers["cache-control"] == "no-store"
    else:
        assert response.json() == {"served": True}


def test_a_call_naming_no_version_is_served() -> None:
    assert _client("1.4.0").get("/chats").status_code == 200


def test_health_routes_are_served_to_an_old_build() -> None:
    """Monitors and the phone's connection check read them: an old build is no outage."""
    response = _client("1.4.0").get("/health/dependencies", headers={APP_VERSION_HEADER: "1.0.0"})
    assert response.status_code == 200


def test_an_old_builds_sign_out_still_revokes_its_session() -> None:
    """A sign-out owed from before the minimum rose must still end the session, or the
    account's pushes keep reaching a phone it left (lib/auth/pendingLogout.ts)."""
    response = _client("1.4.0").post("/auth/logout", headers={APP_VERSION_HEADER: "1.0.0"})
    assert response.status_code == 200


def test_off_by_default_every_version_is_served() -> None:
    assert Settings.model_fields["min_app_version"].default == ""
    response = _client("").get("/chats", headers={APP_VERSION_HEADER: "0.0.1"})
    assert response.status_code == 200


def test_an_old_builds_socket_is_closed_before_it_opens() -> None:
    # The test client shows the close code; a real server answers the handshake 403.
    client = _client("1.4.0")
    with pytest.raises(WebSocketDisconnect) as refused:
        with client.websocket_connect("/ws/chat?app_version=1.3.0"):
            pass
    assert refused.value.code == UPDATE_REQUIRED_CLOSE_CODE
    with client.websocket_connect("/ws/chat?app_version=1.4.0") as socket:
        assert socket.receive_json() == {"served": True}


@pytest.mark.parametrize(
    "value", ["1.x", "v1.4", "1.4.0+42", "1.4.0.1", "latest", "1,4,0", "1.4,1", "1.4.0-beta"]
)
def test_a_mistyped_minimum_stops_the_boot(value: str) -> None:
    with pytest.raises(ValidationError, match="MIN_APP_VERSION"):
        Settings(min_app_version=value)


def test_the_minimum_is_read_trimmed() -> None:
    assert Settings(min_app_version=" 1.4 ").min_app_version == "1.4"


@pytest.mark.parametrize(
    "stores",
    [
        {"share_app_store_url": ""},
        {"share_play_store_url": " "},
        {"share_app_store_url": "apps.apple.com/app/raylem/id123"},
    ],
)
def test_production_refuses_a_forced_update_with_nowhere_to_update(stores: dict[str, str]) -> None:
    settings = production_settings(
        min_app_version="1.4.0",
        **{"share_app_store_url": _APP_STORE, "share_play_store_url": _PLAY_STORE, **stores},
    )
    with pytest.raises(RuntimeError, match="SHARE_APP_STORE_URL and SHARE_PLAY_STORE_URL"):
        validate_production_settings(settings)


def test_production_boots_with_a_forced_update_and_both_stores() -> None:
    validate_production_settings(
        production_settings(
            min_app_version="1.4.0",
            share_app_store_url=_APP_STORE,
            share_play_store_url=_PLAY_STORE,
        )
    )
    # Off, no store address is needed.
    validate_production_settings(production_settings(share_app_store_url=""))
