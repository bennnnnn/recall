"""How a chat turn lets go of what it started when it ends before its reply saved: the reads
it began beside the reply, the pictures it was drawing, and the user's row still landing.
Split out of ``stream_entry``, which uses them for new and regenerated turns alike."""

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from app.modules.chat.chart_turn import stop_chart
from app.modules.chat.decision.posed_read import stop_posed_read
from app.modules.chat.decision.turn_decision import TurnDecision, drop_read, stop_query_read
from app.modules.chat.figure_turn import stop_figure
from app.modules.chat.formal_turn import stop_formal
from app.modules.chat.turn_prep import StreamContext, await_user_message_persist

logger = logging.getLogger(__name__)


@contextmanager
def reads_stopped_on_error(live_read: asyncio.Task[TurnDecision | None] | None) -> Iterator[None]:
    """A turn that fails before its reply streams (a quota refusal, a prepare or an
    intercept error) stops the reads it started: nothing will ask them any more, and each
    call would run, billed, to its own timeout."""
    try:
        yield
    except BaseException:
        stop_posed_read()
        drop_read(live_read)
        raise


def stop_pictures(ctx: StreamContext) -> None:
    """A turn that ends before its reply saved draws nothing, and reads nothing more."""
    stop_posed_read()
    stop_query_read(ctx.live_read)
    if ctx.reply_picture is not None:
        ctx.reply_picture.cancel()
    stop_figure(ctx)
    stop_chart(ctx)
    stop_formal(ctx)


async def end_new_turn(ctx: StreamContext, chat_id: UUID) -> None:
    """A turn that failed before its reply saved draws nothing; the user's row still lands."""
    stop_pictures(ctx)
    try:
        await await_user_message_persist(ctx)
    except Exception:
        logger.exception("User message persist failed chat_id=%s", chat_id)
