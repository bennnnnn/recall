"""Profile helpers — pure normalize wrappers + user-facing location labels."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from app.core.config import Settings
from app.core.validation import normalize_display_name as normalize_display_name
from app.models.orm import User


def user_location_label(user: User) -> str | None:
    """Device-synced city/region when the user has location enabled."""
    if not user.location_enabled:
        return None
    text = (user.location or "").strip()
    return text or None


def normalize_client_location(raw: str | None) -> str | None:
    """Trim and validate a one-shot location label from the client."""
    if raw is None:
        return None
    text = " ".join(str(raw).strip().split())
    if not text or len(text) > 200:
        return None
    return text


def normalize_client_coordinates(
    latitude: float | None,
    longitude: float | None,
) -> tuple[float, float] | None:
    """Validate paired GPS coordinates from the client."""
    if latitude is None and longitude is None:
        return None
    if latitude is None or longitude is None:
        return None
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None
    return latitude, longitude


def effective_location_label(user: User, client_location: str | None = None) -> str | None:
    """Fresh client GPS label when location is enabled; otherwise profile city."""
    if not user.location_enabled:
        return None
    normalized = normalize_client_location(client_location)
    if normalized:
        return normalized
    text = (user.location or "").strip()
    return text or None


def settings_for_user(settings: Settings, user: User | None) -> Settings:
    """The server's switches narrowed by the user's own, for one of their turns.

    Every search path reads these two server switches: forced search, the web_search tool
    and live talk read ``web_search_enabled``; photo lookups and a photo above an answer read
    ``image_search_enabled``. A user who turned either off (Settings → Data controls) is
    covered everywhere by this one copy.
    """
    if user is None:
        return settings
    # ``is False``: a row not saved yet holds None, and both columns default on.
    off = {
        name: False
        for name in ("web_search_enabled", "image_search_enabled")
        if getattr(user, name, None) is False
    }
    return settings.model_copy(update=off) if off else settings


def with_ai_data_consent(fields: Mapping[str, Any], *, now: datetime) -> dict[str, Any]:
    """Profile fields to write, with the client's consent answer turned into its column.

    ``ai_data_consent: true`` stores ``now`` (the server's clock, never the client's),
    ``false`` withdraws the agreement, and an absent or null answer leaves it alone.
    """
    updated = {key: value for key, value in fields.items() if key != "ai_data_consent"}
    agreed = fields.get("ai_data_consent")
    if agreed is not None:
        updated["ai_data_consent_at"] = now if agreed else None
    return updated


def with_location_saved(
    fields: Mapping[str, Any], *, now: datetime, location_on: bool
) -> dict[str, Any]:
    """Profile fields to write, with a place the phone sent stamped as saved ``now``.

    Only the phone writes ``location``, from a fix it read: sent again unchanged, the place
    is still current. Cleared, it has no time. A turn without a fix of its own trusts the
    saved place only while it is recent (``chat.turn_prep.saved_place``). A place sent while
    Location is, or ends up, off is not saved: a background save that lands after the user
    turned Location off would bring their place back, newly dated (review, 2026-11-09).
    """
    updated = dict(fields)
    if "location" not in fields:
        return updated
    if fields.get("location") and not location_on:
        del updated["location"]
        return updated
    updated["location_saved_at"] = now if fields.get("location") else None
    return updated


def with_location_choice(fields: Mapping[str, Any], *, now: datetime) -> dict[str, Any]:
    """Profile fields to write, with a Location switch the user set stamped as chosen.

    ``location_chosen_at`` tells a switch turned off from one never chosen, which the phone
    asks about; only an on or off from the client stamps it (``now``, the server's clock).
    """
    updated = dict(fields)
    if isinstance(fields.get("location_enabled"), bool):
        updated["location_chosen_at"] = now
    return updated
