"""One log line for each database statement that took too long, with the ids of its turn or job.

Neon keeps its own list of slow statements, but not who asked: this line carries the request,
turn and job it ran in (``core/log_context``), so a slow reply leads to its query. The time is
the caller's wait, a lock's or a busy event loop's included. The statement is logged as sent,
with ``$1`` where a value goes: the values are messages and memories, and never logged.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

SLOW_SECONDS = 1.0
_SHOWN_CHARS = 400


def install(engine: Engine) -> None:
    """Log ``engine``'s statements that take ``SLOW_SECONDS`` or longer."""

    @event.listens_for(engine, "before_cursor_execute")
    def _started(
        _connection: Any, _cursor: Any, _statement: str, _params: Any, context: Any, _many: bool
    ) -> None:
        context.statement_started_at = time.monotonic()

    @event.listens_for(engine, "after_cursor_execute")
    def _finished(
        _connection: Any, _cursor: Any, statement: str, _params: Any, context: Any, _many: bool
    ) -> None:
        took = time.monotonic() - context.statement_started_at
        if took >= SLOW_SECONDS:
            shown = " ".join(statement.split())[:_SHOWN_CHARS]
            logger.warning("slow_query ms=%d statement=%s", took * 1000, shown)
