"""A failed backfill write says why (its kind and the database's code), never what."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.modules.conversation import history_rag


class _ForeignKeyViolation(Exception):
    sqlstate = "23503"


@pytest.mark.asyncio
async def test_a_failed_write_logs_its_kind_and_code_never_the_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.WARNING, logger=history_rag.__name__)
    # asyncpg's adapted error carries the database's code.
    failure = IntegrityError("INSERT … 'private words'", {"text": "x"}, _ForeignKeyViolation())
    vector: list[float] | None = None
    rows = [(uuid4(), uuid4(), "chat", [(0, "private words", vector)])]
    store = AsyncMock(side_effect=[failure, None])
    with patch.object(history_rag, "_store", store):
        stored = await history_rag._store_each_that_can(Settings(), uuid4(), rows)
    assert stored == 1
    line = next(r.getMessage() for r in caplog.records if "one write failed" in r.getMessage())
    assert "error=_ForeignKeyViolation sqlstate=23503" in line
    assert "private words" not in line
