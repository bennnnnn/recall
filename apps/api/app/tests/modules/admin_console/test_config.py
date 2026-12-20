"""The admin listens on this Mac only, and names its databases from the environment."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from app.modules.admin_console import __main__ as entry
from app.modules.admin_console.config import (
    AdminConsoleSettings,
    NotLoopbackError,
    require_loopback,
)

# The address the guard exists to refuse.
_EVERY_INTERFACE = "0.0.0.0"  # noqa: S104


def test_the_loopback_address_is_accepted() -> None:
    assert require_loopback("127.0.0.1") == "127.0.0.1"


@pytest.mark.parametrize(
    "host",
    [
        _EVERY_INTERFACE,
        "::",
        "192.168.1.20",
        "100.112.124.68",
        "localhost",
        "::1",
        "",
    ],
)
def test_any_other_address_is_refused(host: str) -> None:
    with pytest.raises(NotLoopbackError, match=r"127\.0\.0\.1 only"):
        require_loopback(host)


def test_told_to_bind_elsewhere_it_refuses_before_opening_anything(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with (
        patch.object(entry, "open_sources") as open_sources,
        patch.object(entry.uvicorn, "run") as run,
    ):
        assert entry.main(["--host", _EVERY_INTERFACE]) == 2

    open_sources.assert_not_called()
    run.assert_not_called()
    assert "127.0.0.1 only" in capsys.readouterr().err


def test_without_a_read_url_it_refuses_to_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ADMIN_DATABASE_URL", raising=False)
    with patch.object(entry.uvicorn, "run") as run:
        assert entry.main([]) == 2

    run.assert_not_called()
    assert "ADMIN_DATABASE_URL" in capsys.readouterr().err


def test_it_serves_on_the_loopback_address_without_an_access_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ADMIN_DATABASE_URL", "postgresql://reader:pw@db.example.com/neondb")
    with patch.object(entry.uvicorn, "run") as run:
        assert entry.main(["--port", "8099"]) == 0

    run.assert_called_once()
    assert run.call_args.kwargs["host"] == "127.0.0.1"
    assert run.call_args.kwargs["port"] == 8099
    assert run.call_args.kwargs["access_log"] is False


def test_settings_come_from_admin_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_DATABASE_URL", "postgresql://reader@h/db")
    monkeypatch.delenv("ADMIN_WRITE_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://owner@h/db")

    settings = AdminConsoleSettings()

    assert settings.database_url == "postgresql://reader@h/db"
    assert settings.write_database_url == ""


async def test_the_pages_read_through_the_read_only_sessions_of_the_read_url() -> None:
    """Review of #3148: the app's tests hand it a plain session, so this is what holds the
    read side to ``read_session_of`` over the read URL's engine, and the write to its own."""
    from app.modules.admin_console import database

    settings = AdminConsoleSettings(
        database_url="postgresql://reader@db.invalid/raylem",
        write_database_url="postgresql://writer@db.invalid/raylem",
    )
    with (
        patch.object(database, "read_session_of", return_value="read") as read_of,
        patch.object(database, "write_session_of", return_value="write") as write_of,
    ):
        sources = database.open_sources(settings)
    try:
        assert (sources.read, sources.write) == ("read", "write")
        assert read_of.call_args.args[0].url.username == "reader"
        assert write_of.call_args.args[0].url.username == "writer"
    finally:
        await sources.close()
