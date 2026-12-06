"""The files that let a shared link open in the app: iOS universal links, Android app links.

Each names the app and the paths it opens (``/s/*``, a shared chat); the phone routes
them to its read-only view (``apps/mobile/app/s/[id].tsx``). Served from the share host's
``/.well-known/`` only when the app's identity is configured: a team id for iOS, a
signing certificate for Android (docs/PRODUCTION.md, Shared links).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

from app.core.config import Settings
from app.modules.sharing.service import SHARE_PATH

_APP_PATH = f"{SHARE_PATH}/*"
# Where a page's Get Raylem came from, for the stores' install counts.
_GET_APP_REF = "share_page"
_APPLE_DEVICES = ("iphone", "ipad", "ipod")


def apple_app_site_association(settings: Settings) -> dict[str, Any] | None:
    team = settings.apple_team_id.strip()
    bundle = settings.ios_bundle_id.strip()
    if not team or not bundle:
        return None
    app_id = f"{team}.{bundle}"
    return {
        "applinks": {
            "apps": [],
            "details": [
                {
                    "appIDs": [app_id],
                    "components": [{"/": _APP_PATH, "comment": "A shared chat"}],
                    # iOS 12 and older read these two.
                    "appID": app_id,
                    "paths": [_APP_PATH],
                }
            ],
        }
    }


def android_asset_links(settings: Settings) -> list[dict[str, Any]] | None:
    package = settings.android_package.strip()
    fingerprints = [
        value.strip().upper() for value in settings.android_cert_sha256.split(",") if value.strip()
    ]
    if not package or not fingerprints:
        return None
    return [
        {
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {
                "namespace": "android_app",
                "package_name": package,
                "sha256_cert_fingerprints": fingerprints,
            },
        }
    ]


def _with_ref(url: str) -> str:
    parts = urlsplit(url)
    query = "&".join(part for part in (parts.query, urlencode({"ref": _GET_APP_REF})) if part)
    return urlunsplit(parts._replace(query=query))


def get_app_url(settings: Settings, user_agent: str) -> str | None:
    """The page's Get Raylem: the App Store on an iPhone or iPad, Google Play elsewhere,
    either one alone for every device; None with neither set."""
    app_store = settings.share_app_store_url.strip()
    play = settings.share_play_store_url.strip()
    agent = user_agent.lower()
    on_apple = any(device in agent for device in _APPLE_DEVICES)
    chosen = (app_store or play) if on_apple else (play or app_store)
    if not chosen.startswith("https://"):
        return None
    return _with_ref(chosen)
