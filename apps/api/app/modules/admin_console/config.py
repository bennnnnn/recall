"""Where the local admin reads from, and where it may listen."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

# The only address it serves on: this Mac, never the network.
LOOPBACK_HOST = "127.0.0.1"
# Clear of the API (8000) and of the Metro ports ``kill-metro.sh`` stops (8081 to 8090).
DEFAULT_PORT = 8077
# What a browser on this Mac sends as ``Host``; anything else is a page elsewhere reaching
# it through a name that resolves here (DNS rebinding), and is refused (``app``).
LOCAL_HOST_NAMES = (LOOPBACK_HOST, "localhost")


class AdminConsoleSettings(BaseSettings):
    """Read from the environment only, never ``.env``: each run names its database."""

    model_config = SettingsConfigDict(env_prefix="ADMIN_", env_file=None, extra="ignore")

    # A read-only role's URL (docs/PRODUCTION.md, "Local admin"); the dev DATABASE_URL works.
    database_url: str = ""
    # A role that may delete shared links; unset, the admin offers no delete.
    write_database_url: str = ""
    # The jobs Redis, for the failed background jobs; unset, that section says so.
    redis_url: str = ""


class NotLoopbackError(ValueError):
    """The admin was told to listen somewhere other than this Mac."""


def require_loopback(host: str) -> str:
    """``host`` when it is this Mac's loopback address; anything else refuses to start."""
    if host != LOOPBACK_HOST:
        raise NotLoopbackError(
            f"The admin listens on {LOOPBACK_HOST} only, never {host!r}: it shows every "
            "account's plan and costs, and is not for the network."
        )
    return host
