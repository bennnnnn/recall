"""A slow statement leaves one line that names it and its turn, and never its values."""

from __future__ import annotations

import logging

import pytest
from sqlalchemy import create_engine, text

from app.core import slow_queries
from app.core.db import engine as app_engine
from app.core.log_context import bound_log_ids, current_log_ids


def _run(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    engine = create_engine("sqlite://", hide_parameters=True)
    slow_queries.install(engine)
    with caplog.at_level(logging.WARNING), engine.connect() as connection:
        connection.execute(text("SELECT :said\n   AS words"), {"said": "my secret"})
    return [record for record in caplog.records if "slow_query" in record.getMessage()]


def test_a_slow_statement_is_named_without_its_values(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(slow_queries, "SLOW_SECONDS", 0.0)
    (line,) = _run(caplog)
    assert "statement=SELECT ? AS words" in line.getMessage()
    assert "my secret" not in line.getMessage()


def test_a_quick_statement_leaves_no_line(caplog: pytest.LogCaptureFixture) -> None:
    assert _run(caplog) == []


def test_the_app_s_own_engine_is_watched() -> None:
    names = {fn.__module__ for fn in app_engine.sync_engine.dispatch.after_cursor_execute}
    assert "app.core.slow_queries" in names


@pytest.mark.asyncio
async def test_the_line_has_the_turn_it_ran_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """The async engine runs a statement in a greenlet: the ids must follow it there."""
    monkeypatch.setattr(slow_queries, "SLOW_SECONDS", 0.0)
    seen: list[dict[str, str]] = []
    monkeypatch.setattr(
        slow_queries.logger, "warning", lambda *_args: seen.append(dict(current_log_ids()))
    )
    with bound_log_ids(chat_id="chat-1"):
        async with app_engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    assert seen and seen[-1]["chat_id"] == "chat-1"
