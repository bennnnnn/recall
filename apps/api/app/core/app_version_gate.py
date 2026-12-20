"""A forced update: the oldest app version the API serves (``MIN_APP_VERSION``).

A call whose build names a version below it (``X-App-Version``, ``core/client_version.py``)
is refused with 426 ``update_required``, and the phone shows only "Update Raylem" with its
store's link (apps/mobile/components/UpdateRequired.tsx). The refusal carries both stores'
addresses: a build already on phones cannot learn them later. A chat or live talk socket
below it is closed before it opens; the phone's next call over HTTP gets the 426.

A call naming no version, or one this cannot read, is served: a monitor, a webhook, a
shared link's page, the web client. So is every ``/health`` route, which monitors and the
phone's connection check read, and a sign-out: an old build's owed sign-out must still
revoke its session, or its account's pushes keep reaching a phone it left. Off (empty) by
default.

The version compared is the release (``1.4.0``), never the build number: iOS and Android
count builds apart. So a release that may need to be forced must raise ``version`` in
apps/mobile/app.json (docs/ROLLBACK.md).
"""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.app_release import release_numbers
from app.core.client_version import client_app_version

UPDATE_REQUIRED_CODE = "update_required"
UPDATE_REQUIRED_MESSAGE = "This version of Raylem is no longer supported. Update it to continue."
UPDATE_REQUIRED_STATUS = 426
# A socket refused before it opens. A real server answers the handshake 403, so the phone
# sees only a failed socket and falls back to HTTP, where it gets the 426.
UPDATE_REQUIRED_CLOSE_CODE = 4426
_SERVED_PREFIX = "/health"
_SERVED_PATHS = frozenset({"/auth/logout"})


def update_required_detail(app_store_url: str, play_store_url: str) -> dict[str, str]:
    """The 426's ``detail``: the code the phone switches on, the English, the stores."""
    return {
        "code": UPDATE_REQUIRED_CODE,
        "message": UPDATE_REQUIRED_MESSAGE,
        "app_store_url": app_store_url,
        "play_store_url": play_store_url,
    }


class AppVersionGateMiddleware:
    """Pure ASGI, as the request-id middleware is: sockets are gated too."""

    def __init__(
        self, app: ASGIApp, *, minimum: str, app_store_url: str, play_store_url: str
    ) -> None:
        self.app = app
        self._minimum = release_numbers(minimum) if minimum.strip() else None
        self._detail = update_required_detail(app_store_url.strip(), play_store_url.strip())

    def _too_old(self, scope: Scope) -> bool:
        if self._minimum is None or scope["type"] not in ("http", "websocket"):
            return False
        path = str(scope.get("path", ""))
        if path.startswith(_SERVED_PREFIX) or path in _SERVED_PATHS:
            return False
        version = client_app_version(scope)
        release = release_numbers(version) if version else None
        return release is not None and release < self._minimum

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self._too_old(scope):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": UPDATE_REQUIRED_CLOSE_CODE})
            return
        response = JSONResponse(
            status_code=UPDATE_REQUIRED_STATUS,
            content={"detail": self._detail},
            headers={"Cache-Control": "no-store"},
        )
        await response(scope, receive, send)
