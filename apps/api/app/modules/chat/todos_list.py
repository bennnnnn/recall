# ruff: noqa: RUF002 - the docstring quotes a Russian message
"""The to-do list in the prompt of a turn the read says asks about it, in any language.

"что у меня в списке задач?": the turn's read said it asks what the list holds, but the
rows are read back only for an English message (``finalize.finalize_todos``), and the word
rules that load the list for the prompt read no Russian, so the model answered that it
could not see the list (local review of #2759). A message the read says asks about the list
gets it, whatever its words; one whose words loaded it already keeps that one.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from app.core.config import Settings
from app.modules import todos as todos_service
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.turn_trace import note_prompt_rule

if TYPE_CHECKING:
    from app.modules.chat.turn_prep.context import StreamContext

logger = logging.getLogger(__name__)


def _has_the_list(messages: list[dict[str, str]]) -> bool:
    return any(
        message.get("role") == "system" and todos_service.TODO_HINT in str(message.get("content"))
        for message in messages
    )


# The list loads for the reply from these odds, below the read-back's ``TODOS_AT``: "is my
# dentist thing this week or next" reads under 0.9 and is the model's to answer, and a dentist
# visit saved only as a to-do must still reach it (review of #2959; the line was 0.5 before).
TODOS_LIST_AT = 0.5


def _may_ask_the_list(read: TurnDecision) -> bool:
    """The read says the message asks about the list, or may (``TODOS_LIST_AT``)."""
    odds = read.todos_odds
    return read.todos is True or (odds is not None and odds >= TODOS_LIST_AT)


async def load_the_list(ctx: StreamContext, settings: Settings, read: TurnDecision | None) -> None:
    """The user's to-dos before their message, when the read says it asks about them."""
    if read is None or not _may_ask_the_list(read) or ctx.user is None:
        return
    if _has_the_list(ctx.prompt_messages):
        return
    from app.core import pool_liveness
    from app.core.db import SessionLocal

    user = ctx.user
    try:
        # Read while the reply waits to start: outside a transaction, a round trip a read.
        section = await pool_liveness.run_read_unit(
            SessionLocal,
            lambda session: todos_service.build_todos_system_section(
                session,
                user,
                settings,
                client_timezone=ctx.user_timezone,
                query_text=ctx.user_message_content,
                asked=True,
            ),
        )
    except Exception:  # The list is context: without it the reply says what it can.
        logger.warning("To-do list not loaded for the read", exc_info=True)
        return
    if section:
        note_prompt_rule("read.todos_list")
        ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, section)
