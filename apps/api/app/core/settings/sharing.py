"""Shared links: a chat's public read-only copy, its page and the app links that open it."""

from pydantic import BaseModel


class SharingSettings(BaseModel):
    # The kill switch: off, creating, listing and opening a link all answer 404.
    share_links_enabled: bool = True
    # Where a link points: ``{public_share_base_url}/s/{id}``, a host that serves the API's
    # ``/s/*`` and ``/.well-known/*`` (docs/PRODUCTION.md, Shared links). Empty (local dev):
    # the API's own address, as the request reached it.
    public_share_base_url: str = ""
    # The store listings. The page's Get Raylem button: the App Store for an iPhone or
    # iPad, Google Play for anything else; either alone serves both. Neither set: no
    # button. A forced update's refusal carries both too (edge section, MIN_APP_VERSION).
    share_app_store_url: str = ""
    share_play_store_url: str = ""
    # Universal links (iOS): ``/.well-known/apple-app-site-association`` names
    # ``{apple_team_id}.{ios_bundle_id}`` (the team id is the auth section's, the one Sign in
    # with Apple uses); without a team id it is not served.
    ios_bundle_id: str = "com.raylem.app"
    # App links (Android): ``/.well-known/assetlinks.json`` names the package and the
    # SHA-256 fingerprints of its signing certificates (comma-separated, Play's app signing
    # key first); without one it is not served.
    android_package: str = "com.raylem.app"
    android_cert_sha256: str = ""
