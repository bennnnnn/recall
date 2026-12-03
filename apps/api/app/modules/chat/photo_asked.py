"""A photo the turn's read says the message asks for, which no lookup answered: the reply
opens with it.

"ok 185 it is. random q, can you show me a picture of the Entoto mountains near addis? i miss
home lol": the read said photo, but the words that find what to look up read a message from
its start, found nothing, and the reply said "I can't draw or show you a picture here"
(500-turn chat test, 2026-12-03). Reading each clause for the ask instead cut "Mt. Everest"
to "Mt" and answered a question in the next sentence with the photo alone (review of #2761).
So the reply's model writes the search, as the answer photo and a multi-part message's photo
part already do: it opens with a ```photo fence the app swaps for a real photo
(``images.answer_photo``), then answers the rest of the message.

Not when a lookup ran and found none or the day's photos are used (``photo_missed``), nor for
a message of several requests, whose contract asks for its photo part already.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.config import Settings
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt_constants.visuals import PHOTO_ASKED_NOTE
from app.modules.chat.turn_prep.reading import plan_of
from app.modules.chat.turn_trace import note_prompt_rule

if TYPE_CHECKING:
    from app.modules.chat.turn_prep.context import StreamContext


def open_with_the_photo(ctx: StreamContext, settings: Settings, read: TurnDecision | None) -> None:
    """The note asking the reply to open with the photo the read says was asked for."""
    if read is None or read.picture != "photo" or not settings.image_search_enabled:
        return
    if ctx.photo_missed or ctx.instant_reply is not None or ctx.user is None:
        return
    if plan_of(ctx.user_message_content or "", settings).multi:
        return
    ctx.no_answer_photo = False
    note_prompt_rule("read.photo_asked")
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, PHOTO_ASKED_NOTE)
