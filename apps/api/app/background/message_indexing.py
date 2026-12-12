"""Background job: index chat turns into pgvector chunks for history RAG."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.core.config import Settings
from app.core.db import SessionLocal
from app.modules.conversation import history_rag as chat_history_rag
from app.modules.memory import confirm_said_again
from app.modules.memory.switch import memory_switch_on

logger = logging.getLogger(__name__)


async def index_message_job(settings: Settings, payload: dict[str, Any]) -> None:
    """Best-effort — never raises into the chat path (jobs runner catches)."""
    if not settings.chat_history_rag_enabled:
        return
    try:
        user_id = UUID(str(payload["user_id"]))
        chat_id = UUID(str(payload["chat_id"]))
        assistant_message_id = UUID(str(payload["assistant_message_id"]))
    except (KeyError, TypeError, ValueError):
        logger.warning("message_index job missing ids payload=%s", payload)
        return
    # A job queued before the turn's line rode in its payload has none: the chat's latest.
    user_message_id = _optional_id(payload.get("user_message_id"))

    count = await chat_history_rag.index_turn_messages(
        settings,
        user_id=user_id,
        chat_id=chat_id,
        assistant_message_id=assistant_message_id,
        user_message_id=user_message_id,
        memory_on=memory_switch_on,
    )
    if count:
        logger.info(
            "Indexed chat-history chunks=%s chat_id=%s assistant_message_id=%s",
            count,
            chat_id,
            assistant_message_id,
        )
    if user_message_id is not None and settings.memory_fading_enabled:
        await _keep_said_facts_current(user_id, user_message_id)


async def _keep_said_facts_current(user_id: UUID, message_id: UUID) -> None:
    """The user's line just indexed says a fading fact again: its clock moves
    (``memory.fading``). Best-effort: a failure leaves the clock where it was."""
    try:
        async with SessionLocal() as session:
            kept = await confirm_said_again(session, user_id, message_id, datetime.now(UTC))
            await session.commit()
    except Exception:
        logger.warning("Said-again check failed user_id=%s", user_id, exc_info=True)
        return
    if kept:
        logger.info("Kept facts current user_id=%s facts=%s", user_id, kept)


def _optional_id(raw: object) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(str(raw))
    except ValueError:
        return None
